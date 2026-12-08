"""Evaluate the production replay pipeline offline on held-out labelled passages."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import platform
import sys

import cv2

from camera_worker import CameraRun
from process_clip import CLIPS, ROOT, clip_digest, load_models

sys.path.insert(0, str(ROOT / "backend"))
from traxis.observations import plate_key


def load_labels(manifest):
    if manifest.name.casefold().endswith(".example.json"):
        raise ValueError("The example manifest is excluded. Save your own labels as data/clips/heldout-labels.json.")
    groups = defaultdict(list)
    sample = json.loads(manifest.read_text(encoding="utf-8-sig"))
    if not isinstance(sample, list) or not sample:
        raise ValueError("Provide at least one manually labelled passage.")
    development_clip = CLIPS / "first.mp4"
    development_digest = clip_digest(development_clip) if development_clip.is_file() else None
    for label in sample:
        clip = (CLIPS / label["clip"]).resolve()
        if (not clip.is_relative_to(CLIPS.resolve()) or not clip.is_file()
                or clip.name.casefold() == "first.mp4"):
            raise ValueError("Use held-out clips under data/clips. first.mp4 is a development clip.")
        if label["plate"] is not None and not plate_key(label["plate"]):
            raise ValueError("Use an exact readable plate, or null for a manually unreadable passage.")
        start, end = label["start_ms"], label["end_ms"]
        if not isinstance(start, int) or not isinstance(end, int) or not 0 <= start < end:
            raise ValueError("Each passage must have a valid start_ms and end_ms.")
        if not label["lighting"].strip():
            raise ValueError("Record lighting for every labelled passage.")
        groups[clip].append(label)
    for clip, labels in groups.items():
        if development_digest and clip_digest(clip) == development_digest:
            raise ValueError("A held-out clip duplicates the development clip.")
        labels.sort(key=lambda row: row["start_ms"])
        if any(a["end_ms"] > b["start_ms"] for a, b in zip(labels, labels[1:])):
            raise ValueError("Use non-overlapping labels and keep one target vehicle per window.")
    return groups


def run_clip(clip, models, rate):
    results = []

    def collect(config, track, digest, captured_at, last_ms):
        data = track.metadata(config["name"], digest)
        results.append({"start": track.start_ms, "end": last_ms, "text": data["raw_ocr"],
                        "classification": data["read_status"] if plate_key(data["raw_ocr"]) else "unreadable",
                        "crop": track.best.plate is not None})

    config = {"mode": "running", "source_type": "replay", "source_ref": str(clip.relative_to(CLIPS.resolve())),
              "sample_hz": rate, "name": "Held-out replay"}
    run = CameraRun(config, None, None, save_sighting=collect)
    try:
        while not run.stop.wait(.02):
            run.step(models)
            if run.state == "unavailable":
                raise RuntimeError(f"OpenCV could not decode {clip.name}.")
            if run.state == "ended" and run.pending is None:
                break
        run.flush()
    finally:
        run.stop.set()
    return results


def score(labels, detections):
    # Pair by observed time only. OCR text plays no role in choosing a detection.
    unused = set(range(len(detections)))
    outcomes = []
    for label in labels:
        ranked = []
        for index in unused:
            found = detections[index]
            overlap = min(found["end"] + 1, label["end_ms"]) - max(found["start"], label["start_ms"])
            if overlap > 0:
                ranked.append((overlap, -index, index))
        index = max(ranked)[2] if ranked else None
        match = detections[index] if index is not None else None
        if index is not None:
            unused.remove(index)
        expected = plate_key(label["plate"])
        if expected is None:
            result = "labelled_unreadable"
        elif match is None:
            result = "missed_passage"
        elif expected == plate_key(match["text"]):
            result = "exact_full_plate"
        elif match["crop"] is False:
            result = "plate_not_detected"
        elif not plate_key(match["text"]):
            result = "ocr_unreadable"
        else:
            result = "wrong_plate"
        outcomes.append({"lighting": label["lighting"], "start_ms": label["start_ms"],
                         "end_ms": label["end_ms"], "result": result,
                         "classification": match["classification"] if match else None,
                         "detected": match is not None})
    return outcomes, len(unused)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("labels", nargs="?", type=Path, help="Private JSON manifest of held-out recordings")
    parser.add_argument("--hardware", help="CPU or laptop model and accelerator in use")
    parser.add_argument("--smoke", action="store_true", help="Run the development clip offline without calculating accuracy")
    parser.add_argument("--sample-hz", type=float, default=1)
    args = parser.parse_args()
    if not .2 <= args.sample_hz <= 5:
        parser.error("Choose a sample rate from 0.2 to 5 Hz.")
    cv2.setNumThreads(1)
    if args.smoke:
        if args.labels:
            parser.error("Omit the manifest for a development smoke check.")
        clip = (CLIPS / "first.mp4").resolve()
        if not clip.is_file():
            parser.error("Place first.mp4 in data/clips for the smoke check.")
        results = run_clip(clip, load_models(), args.sample_hz)
        print(json.dumps({"smoke_clip": clip.name, "source": "REPLAY", "sample_hz": args.sample_hz,
                          "passages": len(results), "plate_crops": sum(row["crop"] for row in results),
                          "read_classifications": Counter(row["classification"] for row in results),
                          "held_out_accuracy": "pending test footage"}, indent=2))
        if not results:
            sys.exit("The smoke clip produced no passages.")
        return
    if args.labels is None or not args.hardware:
        parser.error("Provide a private labels manifest and --hardware for evaluation.")
    try:
        groups = load_labels(args.labels)
    except (ValueError, TypeError, AttributeError, KeyError, OSError) as error:
        parser.error(str(error))
    models = load_models()
    observations = []
    extras = 0
    for clip, labels in groups.items():
        rows, extra = score(labels, run_clip(clip, models, args.sample_hz))
        observations.extend(dict(row, clip=clip.name) for row in rows)
        extras += extra
    exact = sum(row["result"] == "exact_full_plate" for row in observations)
    unreadable = sum(row["result"] == "labelled_unreadable" for row in observations)
    readable = len(observations) - unreadable
    print(json.dumps({
        "hardware": args.hardware, "os": platform.platform(), "source": "REPLAY", "sample_hz": args.sample_hz,
        "labelled_clips": len(groups), "labelled_passages": len(observations), "exact_full_plates": exact,
        "exact_marked_readable": sum(row["result"] == "exact_full_plate" and row["classification"] == "readable"
                                      for row in observations),
        "labelled_readable_passages": readable, "exact_rate": exact / readable if readable else None,
        "labelled_unreadable_passages": unreadable, "unmatched_detections": extras, "results": observations,
    }, indent=2))


if __name__ == "__main__":
    main()
