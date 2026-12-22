"""Process a recorded camera clip and submit one sighting per tracked passage."""

import argparse
from dataclasses import dataclass, field
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import sys
import time
from urllib.parse import urlsplit

import cv2
import httpx
import onnxruntime as ort
import torch
from fast_alpr.default_detector import DefaultDetector
from fast_alpr.default_ocr import DefaultOCR
from ultralytics import YOLO

from plate_read import Candidate, overlaps_another_vehicle, read_status


ROOT = Path(__file__).resolve().parents[1]
CLIPS = ROOT / "data" / "clips"
WEIGHTS = ROOT / "data" / "models" / "yolo11n.pt"
VEHICLE_CATEGORIES = {2: "car", 3: "motorcycle", 5: "bus", 7: "truck"}
VEHICLE_CLASSES = list(VEHICLE_CATEGORIES)  # COCO car, motorcycle, bus and truck.
PASSAGE_GAP_MS = 3000


def load_models():
    if not WEIGHTS.is_file():
        raise RuntimeError("Place yolo11n.pt in data/models/ using the README setup command.")
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    providers = ["CPUExecutionProvider"]
    torch.set_num_threads(min(torch.get_num_threads(), 4))
    return (
        YOLO(str(WEIGHTS)),
        DefaultDetector(providers=providers, sess_options=options),
        DefaultOCR(hub_ocr_model="cct-xs-v2-global-model", providers=providers, sess_options=options),
    )


def clip_digest(video):
    digest = sha256()
    with video.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def crop(image, xyxy):
    height, width = image.shape[:2]
    x1, y1, x2, y2 = xyxy
    # A negative slice end would wrap around to the opposite side of the image.
    return image[max(0, math.floor(y1)):max(0, min(height, math.ceil(y2))),
                 max(0, math.floor(x1)):max(0, min(width, math.ceil(x2)))]


def jpeg(image):
    height, width = image.shape[:2]
    if max(height, width) > 1920:
        scale = 1920 / max(height, width)
        image = cv2.resize(image, (max(1, round(width * scale)), max(1, round(height * scale))),
                           interpolation=cv2.INTER_AREA)
    ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 90])
    if not ok:
        raise RuntimeError("Could not encode evidence image.")
    return encoded.tobytes()


@dataclass
class Track:
    track_id: int
    first_frame: int
    start_ms: int
    last_seen_ms: int = field(init=False)
    frame_count: int = 0
    best: Candidate | None = None
    confident_reads: set[str] = field(default_factory=set)

    def sample(self, candidate, plate, vehicle, frame):
        """Optional offline evaluation hook. Never retain extra frames in the worker."""

    def observe(self, frame, vehicle, candidate, detector, ocr, vehicles):
        self.frame_count += 1
        self.last_seen_ms = candidate.timestamp_ms
        results = detector.predict(vehicle)
        plate = None
        for detection in sorted(results, key=lambda item: item.confidence, reverse=True):
            box = detection.bounding_box
            if overlaps_another_vehicle(box, self.track_id, vehicles):
                continue
            plate = crop(vehicle, (box.x1, box.y1, box.x2, box.y2))
            if plate.size:
                candidate.plate_confidence = float(detection.confidence)
                candidate.record_ocr(ocr.predict(plate), plate.shape)
                # Two distinct readings already establish a conflict.
                if candidate.confident_text and len(self.confident_reads) < 2:
                    self.confident_reads.add(candidate.normalized)
                if candidate.needs_lookalike_check and len(self.confident_reads) == 1:
                    # A small change in contrast can expose an unstable lookalike.
                    # This second pass can only veto readability. Keep original text and pixels.
                    smooth = cv2.GaussianBlur(plate, (3, 3), .7)
                    sharper = cv2.addWeighted(plate, 2, smooth, -1, 0)
                    check = Candidate(candidate.timestamp_ms, candidate.vehicle_confidence)
                    check.record_ocr(ocr.predict(sharper), plate.shape)
                    if candidate.conflicts_with(check):
                        self.confident_reads.add(check.normalized)
                break
        self.sample(candidate, plate, vehicle, frame)
        if self.best is None or candidate.rank() > self.best.rank():
            # The detection box is useful for OCR, but can enclose only part of a vehicle.
            candidate.vehicle = jpeg(frame)
            candidate.plate = jpeg(plate) if plate is not None and plate.size else None
            self.best = candidate

    def metadata(self, camera, digest):
        candidate = self.best
        status = read_status(candidate.normalized, candidate.reliable, self.confident_reads)
        return {
            "camera": camera, "clip_sha256": digest, "first_frame": self.first_frame, "track_id": self.track_id,
            "passage_start_ms": self.start_ms, "timestamp_ms": candidate.timestamp_ms,
            "frame_count": self.frame_count, "raw_ocr": candidate.raw_ocr, "read_status": status,
            "vehicle_confidence": candidate.vehicle_confidence, "plate_confidence": candidate.plate_confidence,
            "ocr_confidence": candidate.ocr_confidence, "vehicle_category": candidate.vehicle_category,
        }


def passages(video, models, stride):
    vehicle_model, plate_model, ocr = models
    capture = cv2.VideoCapture(str(video))
    active: dict[int, Track] = {}
    try:
        if not capture.isOpened():
            raise RuntimeError("OpenCV could not open the clip. Try an H.264 MP4.")
        fps = capture.get(cv2.CAP_PROP_FPS)
        if not math.isfinite(fps) or fps <= 0:
            raise RuntimeError("The clip has no usable frame rate.")
        frame_index = -1
        previous_ms = -1
        while True:
            ok, frame = capture.read()
            if not ok:
                break
            frame_index += 1
            if frame_index % stride:
                continue
            decoder_ms = capture.get(cv2.CAP_PROP_POS_MSEC)
            if not math.isfinite(decoder_ms) or decoder_ms <= previous_ms:
                decoder_ms = frame_index * 1000 / fps
            timestamp_ms = max(previous_ms, round(decoder_ms))
            previous_ms = timestamp_ms
            result = vehicle_model.track(frame, persist=True, tracker="bytetrack.yaml", device="cpu",
                                         classes=VEHICLE_CLASSES, agnostic_nms=True, verbose=False)[0]
            boxes = result.boxes
            if boxes.id is not None:
                ids = boxes.id.int().tolist()
                coords_list = boxes.xyxy.tolist()
                vehicles = dict(zip(ids, coords_list))
                for track_id, coords, confidence, category in zip(
                        ids, coords_list, boxes.conf.tolist(), boxes.cls.int().tolist()):
                    vehicle = crop(frame, coords)
                    if not vehicle.size:
                        continue
                    if track_id not in active:
                        active[track_id] = Track(track_id, frame_index, timestamp_ms)
                    track = active[track_id]
                    candidate = Candidate(timestamp_ms, confidence, vehicle_category=VEHICLE_CATEGORIES.get(category))
                    track.observe(frame, vehicle, candidate, plate_model, ocr, vehicles)
            # ByteTrack may reuse the ID after a long absence at low sample rates.
            expired = [key for key, track in active.items() if timestamp_ms - track.last_seen_ms > PASSAGE_GAP_MS]
            for key in expired:
                yield active.pop(key)
        if frame_index < 0:
            raise RuntimeError("The clip contains no decodable frames.")
        yield from sorted(active.values(), key=lambda track: (track.start_ms, track.first_frame))
    finally:
        capture.release()


def submit(client, metadata, candidate):
    files = {"vehicle": ("vehicle.jpg", candidate.vehicle, "image/jpeg")}
    if candidate.plate is not None:
        files["plate"] = ("plate.jpg", candidate.plate, "image/jpeg")
    for attempt in range(3):
        try:
            response = client.post("api/sightings", data={"metadata": json.dumps(metadata)}, files=files)
        except httpx.RequestError:
            if attempt == 2:
                raise RuntimeError("Could not connect to the TRAXIS API. Rerun the same command to retry.") from None
        else:
            if response.is_success:
                return response.json()
            if response.status_code < 500 or attempt == 2:
                raise RuntimeError(f"TRAXIS API rejected the sighting (HTTP {response.status_code}).")
        time.sleep(2 ** attempt)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("clip", nargs="?", help="Clip filename or path under data/clips/")
    parser.add_argument("--camera", help="Camera label for this recording")
    parser.add_argument("--stride", type=int, default=3, help="Run inference every N frames")
    parser.add_argument("--api", default=os.getenv("TRAXIS_API_URL", "http://127.0.0.1:8000"))
    parser.add_argument("--check-models", action="store_true", help="Load all three models on this laptop")
    args = parser.parse_args()
    if args.check_models:
        load_models()
        print("Vehicle, plate and OCR models loaded.")
        return
    camera = (args.camera or "").strip()
    if not args.clip or not camera or args.stride < 1:
        parser.error("Supply a clip and --camera, and use a positive --stride.")
    if len(camera) > 120 or any(ord(character) < 32 for character in camera):
        parser.error("Supply a camera label of up to 120 characters without control characters.")
    path = Path(args.clip)
    if len(path.parts) == 1:
        path = CLIPS / path
    video = path.resolve()
    if not video.is_relative_to(CLIPS.resolve()) or not video.is_file():
        parser.error("Supply an existing video under data/clips/.")
    token = os.getenv("TRAXIS_INGEST_TOKEN", "").strip()
    if not token:
        raise RuntimeError("TRAXIS_INGEST_TOKEN")
    endpoint = urlsplit(args.api)
    if endpoint.scheme != "https" and not (
        endpoint.scheme == "http" and endpoint.hostname in {"localhost", "127.0.0.1", "::1"}
    ):
        parser.error("Use HTTPS for a remote API.")
    digest = clip_digest(video)
    count = 0
    with httpx.Client(base_url=args.api.rstrip("/") + "/", headers={"Authorization": f"Bearer {token}"},
                      timeout=60) as client:
        for track in passages(video, load_models(), args.stride):
            reply = submit(client, track.metadata(camera, digest), track.best)
            action = "Saved" if reply["created"] else "Already saved"
            print(f"{action} sighting {reply['id']} at {track.best.timestamp_ms} ms ({track.frame_count} frames).")
            count += 1
    if not count:
        raise RuntimeError("No vehicle passages detected. Try --stride 1 or a clearer clip.")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError) as error:
        sys.exit(str(error))
