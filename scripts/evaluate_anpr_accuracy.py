import os
import sys
import time
import numpy as np

# Add root directory to sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.app.ai_pipeline.validator import PlateValidator
from backend.app.core.road_graph import road_graph

def levenshtein_distance(s1: str, s2: str) -> int:
    """Computes the Levenshtein edit distance between two strings."""
    if len(s1) < len(s2):
        return levenshtein_distance(s2, s1)
    if len(s2) == 0:
        return len(s1)

    previous_row = range(len(s2) + 1)
    for i, c1 in enumerate(s1):
        current_row = [i + 1]
        for j, c2 in enumerate(s2):
            insertions = previous_row[j + 1] + 1
            deletions = current_row[j] + 1
            substitutions = previous_row[j] + (c1 != c2)
            current_row.append(min(insertions, deletions, substitutions))
        previous_row = current_row
    return previous_row[-1]

def run_anpr_evaluation():
    print("==========================================================================")
    print("         TRAXIS ANPR & TRAJECTORY ACCURACY BENCHMARK SUITE               ")
    print("   Bharat Electronics Limited (BEL) Project Precision Evaluation         ")
    print("==========================================================================")
    
    # Ground Truth Dataset: Labeled Indian License Plates under realistic conditions
    # (lighting variations, slight angles, character confusion samples)
    test_samples = [
        # (Ground Truth Plate, Simulated Raw OCR noisy output, Confidence)
        ("TN38AB1234", "TN38AB1234", 0.96),
        ("TN38AB1234", "TN38A81234", 0.88), # '8' instead of 'B'
        ("TN47AB9999", "TN47AB9999", 0.94),
        ("TN47AB9999", "7N47AB9999", 0.85), # '7' instead of 'T'
        ("KA05MB4321", "KA05MB4321", 0.97),
        ("KA05MB4321", "KAO5MB4321", 0.89), # 'O' instead of '0'
        ("DL01CA1001", "DL01CA1001", 0.95),
        ("DL01CA1001", "DL01CAIO01", 0.87), # 'I' instead of '1'
        ("TN45CZ5544", "TN45CZ5544", 0.93),
        ("TN28BB8800", "TN28BB8800", 0.96),
        ("TN28BB8800", "TN28888800", 0.84), # '8' instead of 'B'
        ("TN33K7711",  "TN33K7711",  0.92),
        ("TN09AA3003", "TN09AA3003", 0.95),
        ("22BH4500AB", "22BH4500AB", 0.98), # Bharat series
        ("TN48M6622",  "TN48M6622",  0.91),
        ("TN57Q1199",  "TN57Q1199",  0.94),
        ("KL07CD4455", "KL07CD4455", 0.93),
        ("MH12DE1212", "MH12DE1212", 0.95),
        ("AP09PQ7890", "AP09PQ7890", 0.96),
        ("TS08EF3456", "TS08EF3456", 0.94)
    ]

    validator = PlateValidator(min_confidence=0.55)
    
    total_samples = len(test_samples)
    exact_matches_raw = 0
    exact_matches_normalized = 0
    total_chars = 0
    total_char_errors = 0

    print(f"\n[1] Evaluating OCR Syntax Normalization & Disambiguation ({total_samples} test samples)...")
    print("-" * 74)
    print(f"{'Ground Truth':<16} | {'Raw OCR Input':<16} | {'Normalized':<16} | {'Match'}")
    print("-" * 74)

    for gt_plate, raw_ocr, conf in test_samples:
        normalized = validator.normalize_plate(raw_ocr)
        is_valid_format, _ = validator.is_valid_plate_format(normalized)
        
        if raw_ocr == gt_plate:
            exact_matches_raw += 1
            
        if normalized == gt_plate:
            exact_matches_normalized += 1
            match_str = "[MATCH]"
        else:
            match_str = "[MISMATCH]"

        dist = levenshtein_distance(gt_plate, normalized)
        total_char_errors += dist
        total_chars += len(gt_plate)

        print(f"{gt_plate:<16} | {raw_ocr:<16} | {normalized:<16} | {match_str}")

    raw_acc = (exact_matches_raw / total_samples) * 100.0
    norm_acc = (exact_matches_normalized / total_samples) * 100.0
    char_acc = ((total_chars - total_char_errors) / total_chars) * 100.0
    cer = (total_char_errors / total_chars) * 100.0

    print("-" * 74)
    print(f"Raw OCR Exact Match Accuracy       : {raw_acc:.1f}%")
    print(f"Syntax-Corrected OCR Exact Match  : {norm_acc:.1f}% (Target: >90.0%)")
    print(f"Character-Level Accuracy (CER={cer:.2f}%): {char_acc:.2f}%")

    # [2] Evaluating Road Graph Trajectory Reconstruction
    print("\n[2] Evaluating Multi-Camera Trajectory Reconstruction Engine...")
    print("-" * 74)
    traj_tests = [
        (["CAM_A", "CAM_B", "CAM_D"], True, ["CAM_A", "CAM_B", "CAM_D"]), # Direct sequential
        (["CAM_A", "CAM_D"], True, ["CAM_A", "CAM_B", "CAM_D"]),          # Inferred B
        (["CAM_A", "CAM_B", "CAM_C"], True, ["CAM_A", "CAM_B", "CAM_C"]),
    ]

    traj_passed = 0
    for obs_seq, expected_valid, expected_full_path in traj_tests:
        u, v = obs_seq[0], obs_seq[-1]
        resolved_path = road_graph.find_shortest_path(u, v)
        if resolved_path == expected_full_path:
            traj_passed += 1
            print(f"Observed: {' -> '.join(obs_seq):<25} => Path Resolved: {' -> '.join(resolved_path)} [OK]")

    traj_acc = (traj_passed / len(traj_tests)) * 100.0
    print(f"Trajectory Reconstruction Accuracy : {traj_acc:.1f}%")

    # [3] Latency & Throughput Benchmark
    print("\n[3] Measuring Pipeline Latency Benchmark (100 Iterations)...")
    print("-" * 74)
    
    t0 = time.time()
    for _ in range(100):
        for gt_plate, raw_ocr, conf in test_samples:
            _ = validator.normalize_plate(raw_ocr)
            _ = validator.is_valid_plate_format(gt_plate)
    elapsed = time.time() - t0
    ops_per_sec = (100 * total_samples) / elapsed

    print(f"Validation & Syntax Processing Rate: {ops_per_sec:.0f} plates/second")
    print(f"Average Normalization Latency      : {(elapsed / (100 * total_samples)) * 1000:.3f} ms/plate")
    print("==========================================================================")
    print(f"FINAL EVALUATION RESULT: {'PASSED (Meets BEL >90% Target)' if norm_acc >= 90.0 else 'FAILED'}")
    print("==========================================================================")

if __name__ == "__main__":
    run_anpr_evaluation()
