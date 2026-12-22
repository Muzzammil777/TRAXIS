"""Evaluate the production replay pipeline offline on held-out labelled passages."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import platform
import sys

import cv2

from camera_worker import CameraRun
from plate_read import read_status
from process_clip import Track, CLIPS, ROOT, clip_digest, load_models

sys.path.insert(0, str(ROOT / "backend"))
from traxis.observations import plate_key
from ocr_scoring import breakdown, consensus, load_watchlist, score


class EvaluationTrack(Track):
    def sample(self, candidate, plate, vehicle, frame):
        if self.frame_count == 1:
            self.samples = []
        has_plate = plate is not None and bool(plate.size)
        gray = cv2.cvtColor(plate, cv2.COLOR_BGR2GRAY) if has_plate else None
        self.samples.append({
            "at": candidate.timestamp_ms, "text": plate_key(candidate.raw_ocr), "crop": has_plate,
            "confidence": candidate.ocr_confidence or 0, "reliable": candidate.reliable,
            "context": round(vehicle.size / frame.size, 4),
            "area": gray.size if has_plate else 0,
            "visible": round(float(((gray > 8) & (gray < 248)).mean()), 2) if has_plate else 0,
            "sharpness": round(float(cv2.Laplacian(gray, cv2.CV_64F).var()), 1) if has_plate else 0,
        })


def quality(sample):
    return {key: sample[key] for key in ("area", "context", "visible", "sharpness")}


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


def run_clip(clip, models, rate, *, calibration=None):
    results = []

    def collect(config, track, digest, captured_at, last_ms):
        data = track.metadata(config["name"], digest)
        candidate = consensus(track.samples)
        key = candidate["text"]
        status = read_status(key, candidate["reliable"], track.confident_reads)
        baseline = next(row for row in track.samples if row["at"] == track.best.timestamp_ms)
        results.append({"trial": {"text": key, "classification": status, "crop": candidate["crop"],
                                  "quality": quality(candidate)},
                        "quality": quality(baseline), "start": track.start_ms, "end": last_ms, "text": data["raw_ocr"],
                        "classification": data["read_status"] if plate_key(data["raw_ocr"]) else "unreadable",
                        "crop": track.best.plate is not None})

    config = {"mode": "running", "source_type": "replay", "source_ref": str(clip.relative_to(CLIPS.resolve())),
              "sample_hz": rate, "name": "Held-out replay", "calibration": calibration or {}}
    run = CameraRun(config, None, None, save_sighting=collect, track_type=EvaluationTrack)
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("labels", nargs="?", type=Path, help="Private JSON manifest of held-out recordings")
    parser.add_argument("--hardware", help="CPU or laptop model and accelerator in use")
    parser.add_argument("--aggregate", type=Path, help="Write the aggregate held-out report for Settings to this file")
    parser.add_argument("--smoke", action="store_true", help="Run the development clip offline without calculating accuracy")
    parser.add_argument("--watchlist", type=Path, help="Private JSON list for offline candidate scoring only")
    parser.add_argument("--sample-hz", type=float, default=1)
    parser.add_argument("--region", nargs=4, type=float, metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"),
                        help="Normalized rectangular detection region shared by all input clips")
    parser.add_argument("--focus-detection", action="store_true", help="Zoom the detector into --region")
    args = parser.parse_args()
    calibration = {}
    if args.region:
        left, top, right, bottom = args.region
        if not (0 <= left < right <= 1 and 0 <= top < bottom <= 1):
            parser.error("Specify a positive rectangle within the normalized frame (0 to 1).")
        calibration = {"roi": [[left, top], [right, top], [right, bottom], [left, bottom]],
                       "focus_detection": args.focus_detection}
    elif args.focus_detection:
        parser.error("--focus-detection requires --region.")
    if not .2 <= args.sample_hz <= 5:
        parser.error("Choose a sample rate from 0.2 to 5 Hz.")
    cv2.setNumThreads(1)
    if args.smoke:
        if args.labels or args.watchlist or args.aggregate:
            parser.error("Omit the manifest and watchlist for a development smoke check.")
        clip = (CLIPS / "first.mp4").resolve()
        if not clip.is_file():
            parser.error("Place first.mp4 in data/clips for the smoke check.")
        results = run_clip(clip, load_models(), args.sample_hz, calibration=calibration)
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
        watchlist = load_watchlist(args.watchlist) if args.watchlist else None
    except (ValueError, TypeError, AttributeError, KeyError, OSError) as error:
        parser.error(str(error))
    models = load_models()
    observations = []
    trial = []
    trial_counts = Counter()
    extras = 0
    candidates = Counter()
    for clip, labels in groups.items():
        detections = run_clip(clip, models, args.sample_hz, calibration=calibration)
        rows, extra, counts = score(labels, detections, watchlist)
        alternative, _, tally = score(labels, [dict(row, **row["trial"]) for row in detections], watchlist)
        trial.extend(dict(row, clip=clip.name) for row in alternative)
        trial_counts.update(tally)
        candidates.update(counts)
        observations.extend(dict(row, clip=clip.name) for row in rows)
        extras += extra
    exact = sum(row["result"] == "exact_full_plate" for row in observations)
    unreadable = sum(row["result"] == "labelled_unreadable" for row in observations)
    readable = len(observations) - unreadable
    exact_readable = sum(row["result"] == "exact_full_plate" and row["classification"] == "readable"
                         for row in observations)
    if args.aggregate:
        aggregate = {
            "format": "traxis-evaluation-v1", "kind": "ocr", "source": "held-out-replay",
            "readable": readable, "exact": exact, "missed": sum(not row["detected"] for row in observations),
            "total": len(observations), "false_candidates": candidates["false"] if watchlist is not None else None,
        }
        args.aggregate.write_text(json.dumps(aggregate, indent=2) + '\n', encoding='utf-8')
        return
    report = {
        "hardware": args.hardware, "os": platform.platform(), "source": "REPLAY", "sample_hz": args.sample_hz,
        "region": args.region, "focus_detection": args.focus_detection,
        "wrong_marked_readable": sum(row["result"] == "wrong_plate" and row["classification"] == "readable"
                                     for row in observations),
        "labelled_clips": len(groups), "labelled_passages": len(observations), "exact_full_plates": exact,
        "exact_marked_readable": exact_readable,
        "labelled_readable_passages": readable, "exact_rate": exact / readable if readable else None,
        "exact_readable_rate": exact_readable / readable if readable else None,
        "labelled_unreadable_passages": unreadable, "unmatched_detections": extras, "results": observations,
    }
    report["by_lighting"] = breakdown(observations)
    trial_exact = sum(row["result"] == "exact_full_plate" for row in trial)
    report["experimental_consensus"] = {
        "by_lighting": breakdown(trial), "results": trial, "exact_full_plates": trial_exact,
        "exact_rate": trial_exact / readable if readable else None,
        "watchlist_counts": trial_counts if watchlist is not None else None,
        "deployment": "offline only",
    }
    if watchlist is not None:
        report["offline_watchlist_candidates"] = {
            "counts": candidates,
            "scope": "Eligible OCR text only; no active-window, retirement, incident, or notification evaluation.",
        }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
