import os
import sys
import time
import cv2
import urllib.request
import numpy as np

# Add project root to sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.app.ai_pipeline.vehicle_detector import VehicleDetector
from backend.app.ai_pipeline.plate_detector import PlateDetector
from backend.app.ai_pipeline.preprocessor import PlatePreprocessor
from backend.app.ai_pipeline.ocr_engine import OCREngine
from backend.app.ai_pipeline.validator import PlateValidator

def diagnose_stream(stream_source="http://192.168.137.234:8080"):
    print("==========================================================")
    print("      TRAXIS LIVE CAMERA & OCR DIAGNOSTIC TOOL           ")
    print("==========================================================")
    print(f"Target Stream: {stream_source}")

    # 1. Fetch live frame
    frame = None
    if str(stream_source).startswith("http"):
        url = stream_source
        if "/video" in url:
            url = url.replace("/video", "/shot.jpg")
        elif not url.endswith(".jpg"):
            url = url.rstrip("/") + "/shot.jpg"
            
        print(f"[*] Fetching HTTP snapshot from {url}...")
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req, timeout=3.0) as resp:
                arr = np.asarray(bytearray(resp.read()), dtype=np.uint8)
                frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
                print(f"[OK] Successfully fetched live frame: {frame.shape[1]}x{frame.shape[0]} px")
        except Exception as e:
            print(f"[ERROR] Could not fetch frame from phone: {e}")
            print("[INFO] Testing with a synthetic test plate image instead...")

    if frame is None:
        # Create a synthetic realistic Indian license plate for diagnosis
        frame = np.ones((480, 640, 3), dtype=np.uint8) * 240
        # Draw car front outline
        cv2.rectangle(frame, (100, 80), (540, 420), (70, 70, 70), -1)
        # Draw white plate with black border (HSRP style)
        cv2.rectangle(frame, (200, 260), (440, 330), (255, 255, 255), -1)
        cv2.rectangle(frame, (200, 260), (440, 330), (0, 0, 0), 2)
        cv2.putText(frame, "IND", (208, 295), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (200, 50, 0), 1)
        cv2.putText(frame, "TN 38 AB 1234", (235, 305), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 0), 2)
        print("[OK] Generated test scene with plate 'TN 38 AB 1234'")

    # Save input frame
    os.makedirs("data", exist_ok=True)
    cv2.imwrite("data/diag_input.jpg", frame)

    # 2. Initialize AI Pipeline Components
    print("\n[*] Initializing AI Pipeline modules...")
    veh_detector = VehicleDetector()
    plate_detector = PlateDetector()
    preprocessor = PlatePreprocessor()
    ocr_engine = OCREngine()
    validator = PlateValidator()

    # 3. Vehicle Detection
    print("\n--- STEP 1: VEHICLE DETECTION ---")
    vehicles = veh_detector.detect_and_track(frame, "CAM_DIAG")
    print(f"Detected Vehicles Count: {len(vehicles)}")
    for i, v in enumerate(vehicles):
        print(f"  Vehicle #{i+1}: {v['vehicle_type']} (Track ID: {v['track_id']}, BBox: {v['bbox']})")

    candidates = []
    if vehicles:
        for v in vehicles:
            candidates.append((v["vehicle_type"], v["vehicle_crop"]))
    else:
        print("[INFO] No vehicle bounding box found -> Using full frame candidate.")
        candidates.append(("CAR", frame))

    # 4. Plate Localization & OCR
    print("\n--- STEP 2: PLATE LOCALIZATION & OCR ---")
    for idx, (v_type, crop) in enumerate(candidates):
        print(f"\nEvaluating Candidate #{idx+1} ({v_type}, Size: {crop.shape[1]}x{crop.shape[0]}):")
        
        # A. Plate Detection
        plate_res = plate_detector.detect_plate(crop)
        if plate_res is not None:
            p_bbox, p_conf, p_crop = plate_res
            print(f"  Plate Detector Output: BBox={p_bbox}, Conf={p_conf:.2f}, Size={p_crop.shape[1]}x{p_crop.shape[0]}")
        else:
            p_crop = crop
            print("  Plate Detector: Fallback to crop")

        cv2.imwrite(f"data/diag_plate_crop_{idx}.jpg", p_crop)

        # B. Preprocessing
        enh_gray, binary_thresh = preprocessor.preprocess(p_crop)
        cv2.imwrite(f"data/diag_enhanced_{idx}.jpg", enh_gray)

        # C. EasyOCR Raw Read
        print("  Running EasyOCR raw read...")
        raw_res = ocr_engine.reader.readtext(p_crop, detail=1) if ocr_engine.reader else []
        print(f"  EasyOCR Found {len(raw_res)} text bounding boxes:")
        for r in raw_res:
            print(f"    - Text: '{r[1]}' (Confidence: {r[2]:.2f})")

        # D. OCREngine Combined Processing
        raw_text, ocr_conf, details = ocr_engine.recognize_plate(p_crop, enh_gray)
        print(f"  OCREngine Output: Text='{raw_text}', Confidence={ocr_conf:.2f}")

        # E. Validator Normalization
        normalized = validator.normalize_plate(raw_text)
        is_valid, status = validator.is_valid_plate_format(normalized)
        print(f"  Validator Normalization: Normalized='{normalized}' | Valid={is_valid} ({status})")

        # F. Full Pipeline Event Simulation
        event = validator.add_observation("CAM_DIAG", 101, raw_text, ocr_conf, 0.9)
        if event:
            print(f"  >>> SUCCESS: Pipeline emitted detection event for '{event['plate_number']}'!")
        else:
            print("  >>> Observation rejected by validator thresholds.")

    print("\n==========================================================")
    print("Diagnosis complete. Diagnostic images saved to 'data/' folder.")
    print("==========================================================")

if __name__ == "__main__":
    stream_ip = sys.argv[1] if len(sys.argv) > 1 else "http://192.168.137.234:8080"
    diagnose_stream(stream_ip)
