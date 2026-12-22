"""Run independent camera readers and a shared CPU inference scheduler."""

import argparse
import asyncio
from base64 import b64encode
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
import logging
import os
from pathlib import Path
from threading import Event, Lock, Thread
from time import monotonic, sleep
from upload_queue import UploadQueue
from urllib.parse import urlsplit
from uuid import uuid4
from zipfile import ZipFile

import cv2
import httpx
from dotenv import load_dotenv
from ultralytics.trackers.byte_tracker import BYTETracker
from ultralytics.utils import IterableSimpleNamespace, YAML
from ultralytics.utils.checks import check_yaml

from camera_quality import crossing_direction, detection_window, frame_quality
from camera_sources import CameraSourceError, mjpeg_frames, read_first_mjpeg_frame, replay_frames
from process_clip import (
    Candidate, PASSAGE_GAP_MS, ROOT, Track, VEHICLE_CATEGORIES, VEHICLE_CLASSES, crop, load_models, submit,
)


SPOOL = Path(os.environ.get("TRAXIS_CAMERA_SPOOL", ROOT / "data" / "evidence" / "pending"))
TRACKER_CONFIG = check_yaml("bytetrack.yaml")


class CameraTracker(BYTETracker):
    def __init__(self, rate):
        self.counter = 0
        super().__init__(IterableSimpleNamespace(**YAML.load(TRACKER_CONFIG)), frame_rate=max(1, 3 * rate))

    def reset_id(self):
        # Retain unique IDs across live reconnects inside one camera run.
        pass

    def next_camera_id(self):
        self.counter += 1
        return self.counter

    def init_track(self, results, img=None):
        tracks = super().init_track(results, img)
        for track in tracks:
            track.next_id = self.next_camera_id
        return tracks


@dataclass(frozen=True)
class Frame:
    index: int
    timestamp_ms: int
    image: object
    digest: str
    at: datetime
    arrival: float


def queue_sighting(config, track, digest, captured_at, _last_ms):
    key = uuid4().hex
    target = SPOOL / f"{key}.zip"
    temporary = target.with_suffix(".part")
    data = track.metadata(config["name"], digest)
    data.update(camera_id=config["id"], captured_at=captured_at)
    with ZipFile(temporary, "w") as archive:
        archive.writestr("metadata.json", json.dumps(data))
        archive.writestr("vehicle.jpg", track.best.vehicle)
        if track.best.plate is not None:
            archive.writestr("plate.jpg", track.best.plate)
    temporary.replace(target)


def uploader(base_url, token, stopped, queue):
    with api_client(base_url, token, 12) as client:
        while not stopped.is_set():
            stopped.wait(queue.drain(client, submit, stopped))


def heartbeat(base_url, token, stopped, queue):
    with api_client(base_url, token, 4) as client:
        while not stopped.is_set():
            try:
                client.post("api/agent/heartbeat", json=queue.telemetry()).raise_for_status()
            except (httpx.HTTPError, OSError):
                pass
            stopped.wait(5)


def api_client(base_url, token, timeout):
    return httpx.Client(base_url=base_url.rstrip("/") + "/", timeout=timeout, trust_env=False,
                        headers={"Authorization": f"Bearer {token}"})


def preview_jpeg(image):
    height, width = image.shape[:2]
    scale = 640 / max(height, width)
    if scale < 1:
        image = cv2.resize(image, (max(1, round(width * scale)), max(1, round(height * scale))),
                           interpolation=cv2.INTER_AREA)
    ok, content = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 72])
    return content.tobytes() if ok else None


class CameraRun:
    def __init__(self, config, base_url, token, *, save_sighting=queue_sighting, track_type=Track):
        self.track_type = track_type
        self.config = config
        self.save_sighting = save_sighting
        self.run_id = uuid4().hex
        self.live = config["source_type"] == "mjpeg"
        self.testing = config["mode"] == "test"
        self.rate = config["sample_hz"]
        self.tracker = CameraTracker(self.rate)
        self.calibration = config.get("calibration", {})
        self.roi = self.calibration.get("roi")
        self.roi_contour = None
        self.crossing = self.calibration.get("crossing")
        self.crossing_anchors = {}
        self.crossings_into = self.crossings_out = 0
        self.quality = None
        self.last_quality_at = -100_000
        self.last_motion_at = 0
        self.last_fingerprint = None
        self.unchanged_from = 0
        if self.roi:
            from numpy import array, float32
            self.roi_contour = array(self.roi, dtype=float32)
        self.tracks = {}
        self.lock = Lock()
        self.stop = Event()
        self.latest = None
        self.pending = None
        self.state = "connecting"
        self.reason = None
        self.reconnects = self.malformed_frames = 0
        self.started = monotonic()
        self.finished = None
        self.processed = self.dropped = 0
        self.total_delay = 0.0
        self.last_sample = -100_000
        self.index = 0
        Thread(target=self.read, daemon=True).start()
        if base_url is not None:
            Thread(target=self.publish, args=(base_url, token), daemon=True).start()

    def receive(self, index, timestamp_ms, image, digest):
        frame = Frame(index, timestamp_ms, image, digest, datetime.now(timezone.utc), monotonic())
        # Inspect a small grayscale frame twice a second. Use the configured
        # rate whenever there is motion and retain periodic samples while idle.
        elapsed = timestamp_ms - self.last_quality_at
        quality = self.quality
        if elapsed >= 500:
            gray = cv2.cvtColor(cv2.resize(image, (160, 90)), cv2.COLOR_BGR2GRAY)
            fingerprint = cv2.resize(gray, (32, 18))
            if self.last_fingerprint is not None:
                difference = float(cv2.absdiff(fingerprint, self.last_fingerprint).mean())
                if difference >= 1.5:
                    self.last_motion_at = timestamp_ms
                if difference >= .15:
                    self.unchanged_from = timestamp_ms
            self.last_fingerprint = fingerprint
            self.last_quality_at = timestamp_ms
            quality = frame_quality(gray, max(0, timestamp_ms - self.unchanged_from) / 1000)
        moving = timestamp_ms - self.last_motion_at < 5000
        adaptive = self.live and self.calibration.get("adaptive_sampling")
        rate = self.rate if moving or not adaptive else min(self.rate, max(.2, self.rate / 2))
        with self.lock:
            self.quality = quality
            self.latest = frame
            self.state = "tested" if self.testing else "running"
            self.reason = None
            if not self.testing and timestamp_ms - self.last_sample >= 1000 / rate - 1:
                self.dropped += int(self.pending is not None)
                self.pending = frame
                self.last_sample = timestamp_ms

    def malformed(self):
        with self.lock:
            self.malformed_frames += 1

    def read(self):
        if not self.live:
            try:
                for frame in replay_frames(self.config["source_ref"], self.stop):
                    self.receive(*frame)
                    if self.testing:
                        return
                with self.lock:
                    self.state = "ended"
                    self.finished = monotonic()
            except (ValueError, OSError, cv2.error):
                with self.lock:
                    self.state = "unavailable"
                    self.reason = "replay_unavailable"
            return

        digest = sha256(self.run_id.encode()).hexdigest()
        previous = None
        while not self.stop.is_set():
            try:
                for image in mjpeg_frames(self.config["source_ref"], self.stop, self.malformed):
                    if previous is not None and previous.shape == image.shape and (image == previous).all():
                        continue
                    previous = image
                    self.receive(self.index, round((monotonic() - self.started) * 1000), image, digest)
                    self.index += 1
                    if self.testing:
                        return
            except CameraSourceError as error:
                reason = error.status
            except (ValueError, OSError, httpx.HTTPError, httpx.InvalidURL, cv2.error):
                reason = "no_frame"
            else:
                reason = "no_frame"
            with self.lock:
                self.state = "stale" if self.latest is not None else "unavailable"
                self.reconnects += 1
                self.reason = reason
            self.stop.wait(1)

    def publish(self, base_url, token):
        sent_frame = None
        last_sent = 0.0
        with api_client(base_url, token, 3) as client:
            while not self.stop.wait(.28):
                now = monotonic()
                with self.lock:
                    frame = self.latest
                    age = None if frame is None else max(0, round((now - frame.arrival) * 1000))
                    status = self.state
                    if self.live and status == "running" and age is not None and age > 3000:
                        status = "stale"
                    elapsed = (self.finished or now) - self.started
                    payload = {
                        "revision": self.config["revision"], "run_id": self.run_id, "status": status,
                        "reason": self.reason, "reconnects": self.reconnects, "malformed_frames": self.malformed_frames,
                        "sequence": frame.index + 1 if frame else 0, "frame_at": frame.at.isoformat() if frame else None,
                        "frame_age_ms": age, "processed": self.processed, "dropped": self.dropped,
                        "quality": self.quality, "crossings_into": self.crossings_into, "crossings_out": self.crossings_out,
                        "elapsed_s": elapsed, "rate_hz": self.processed / max(.001, elapsed),
                        "mean_delay_ms": self.total_delay / self.processed if self.processed else None,
                    }
                if frame is sent_frame and now - last_sent < 1:
                    continue
                # Include the JPEG again on heartbeats so a restarted API can recover its preview cache.
                image = preview_jpeg(frame.image) if frame else None
                files = {"telemetry": (None, json.dumps(payload))}
                if image is not None:
                    files["image"] = ("frame.jpg", image, "image/jpeg")
                try:
                    result = client.post(f"api/agent/cameras/{self.config['id']}/preview", files=files)
                except httpx.HTTPError:
                    continue
                if result.is_success:
                    sent_frame = frame
                    last_sent = now

    def step(self, models):
        with self.lock:
            frame, self.pending = self.pending, None
            ended = self.state == "ended"
            latest = self.latest
        if frame is not None:
            delay = (monotonic() - frame.arrival) * 1000
            if delay <= max(1500, 2000 / self.rate):
                self.infer(models, frame)
                with self.lock:
                    self.processed += 1
                    self.total_delay += delay
            else:
                with self.lock:
                    self.dropped += 1
        if self.tracks and (ended or (self.live and latest and monotonic() - latest.arrival > 3)):
            self.flush()
            self.tracker.reset()

    def infer(self, models, frame):
        detector, plate_model, ocr = models
        height, width = frame.image.shape[:2]
        image = frame.image
        left = top = 0
        if self.roi and self.calibration.get("focus_detection"):
            left, top, right, bottom = detection_window(self.roi, width, height)
            image = frame.image[top:bottom, left:right]
        result = detector.predict(image, device="cpu", classes=VEHICLE_CLASSES,
                                  agnostic_nms=True, conf=.10, verbose=False)[0]
        boxes = result.boxes.cpu().numpy()
        if left or top:
            # ByteTrack, the crossing line and evidence all use original frame coordinates.
            boxes.xyxy[:] += (left, top, left, top)
        updated = self.tracker.update(boxes, frame.image)
        vehicles = {int(row[4]): row[:4] for row in updated}
        visible = set()
        for x1, y1, x2, y2, track_id, score, category, _ in updated:
            if self.roi_contour is not None or self.crossing:
                anchor = (float(x1 + x2) / (2 * width), float(y2) / height)
                if self.roi_contour is not None and cv2.pointPolygonTest(self.roi_contour, anchor, False) < 0:
                    continue
                if self.crossing:
                    track_id = int(track_id)
                    visible.add(track_id)
                    previous = self.crossing_anchors.get(track_id)
                    if previous is not None:
                        direction = crossing_direction(*self.crossing, previous, anchor)
                        with self.lock:
                            self.crossings_into += int(direction > 0)
                            self.crossings_out += int(direction < 0)
                    self.crossing_anchors[track_id] = anchor
            vehicle = crop(frame.image, (x1, y1, x2, y2))
            if not vehicle.size:
                continue
            track_id = int(track_id)
            if track_id not in self.tracks:
                track = self.track_type(track_id, frame.index, frame.timestamp_ms)
                self.tracks[track_id] = (track, frame.digest, frame.at)
            track, digest, best_at = self.tracks[track_id]
            best = track.best
            candidate = Candidate(frame.timestamp_ms, float(score), vehicle_category=VEHICLE_CATEGORIES.get(int(category)))
            track.observe(frame.image, vehicle, candidate, plate_model, ocr, vehicles)
            self.tracks[track_id] = (track, digest, frame.at if track.best is not best else best_at)
        if self.crossing:
            self.crossing_anchors = {key: point for key, point in self.crossing_anchors.items() if key in visible}
        expired = [key for key, (track, _, _) in self.tracks.items()
                   if frame.timestamp_ms - track.last_seen_ms > PASSAGE_GAP_MS]
        for key in expired:
            self.persist(self.tracks.pop(key))

    def persist(self, observation):
        track, digest, best_at = observation
        self.save_sighting(self.config, track, digest, best_at.isoformat() if self.live else None, track.last_seen_ms)

    def flush(self):
        for observation in self.tracks.values():
            self.persist(observation)
        self.tracks.clear()
        self.crossing_anchors.clear()


def get_config(base_url, token, stopped, snapshot):
    with api_client(base_url, token, 5) as client:
        while not stopped.is_set():
            try:
                response = client.get("api/agent/cameras")
                response.raise_for_status()
                snapshot["cameras"] = response.json()
            except (httpx.HTTPError, ValueError):
                pass
            stopped.wait(.8)


def connection_tests(base_url, token, stopped):
    with api_client(base_url, token, 4) as client:
        while not stopped.wait(.7):
            try:
                response = client.post("api/agent/camera-tests/claim")
                response.raise_for_status()
                test = response.json()
            except (httpx.HTTPError, ValueError):
                continue
            if not test:
                continue
            try:
                frame = asyncio.run(read_first_mjpeg_frame(test["source_ref"], stopped))
                image = preview_jpeg(frame)
                result = {"status": "ok", "image": b64encode(image).decode("ascii")} if image else {"status": "no_frame"}
            except CameraSourceError as error:
                result = {"status": error.status}
            except cv2.error:
                result = {"status": "no_frame"}
            for _ in range(2):
                try:
                    client.post(f"api/agent/camera-tests/{test['id']}", json=result)
                    break
                except httpx.HTTPError:
                    if stopped.wait(.3):
                        break


def main():
    # An MJPEG URL can contain a private query token even after Basic Auth is extracted.
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)
    load_dotenv(ROOT / "laptop" / ".env")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", default=os.getenv("TRAXIS_API_URL", "http://127.0.0.1:8000"))
    parser.add_argument("--wait-for-api", type=int, default=0, metavar="SECONDS",
                        help="Wait for a starting API before loading the models")
    args = parser.parse_args()
    if args.wait_for_api < 0:
        parser.error("--wait-for-api must be zero or greater.")
    endpoint = urlsplit(args.api)
    local = endpoint.hostname in {"127.0.0.1", "localhost", "::1"}
    if endpoint.scheme != "https" and (endpoint.scheme != "http" or not local):
        parser.error("Use HTTPS for a remote API.")
    token = os.getenv("TRAXIS_INGEST_TOKEN", "").strip()
    if not token and local:
        load_dotenv(ROOT / "backend" / ".env")
        token = os.getenv("TRAXIS_INGEST_TOKEN", "").strip()
    if not token:
        parser.error("TRAXIS_INGEST_TOKEN")
    deadline = monotonic() + args.wait_for_api
    if args.wait_for_api:
        print("Checking the TRAXIS API before loading camera models.", flush=True)
    with api_client(args.api, token, 8) as client:
        failure = "The TRAXIS API is unavailable. Check the API window."
        while True:
            try:
                health = client.get("api/ready")
                if health.status_code == 503 and "schema_migration_required" in health.text:
                    failure = "The TRAXIS database needs a migration. Run Alembic upgrade head against this API's database."
                elif health.status_code == 503:
                    failure = "API dependencies unavailable. Check database and private evidence storage."
                if health.status_code != 404:  # Legacy API
                    health.raise_for_status()
                client.get("api/agent/cameras").raise_for_status()
                break
            except httpx.HTTPStatusError as error:
                if error.response.status_code < 500:
                    parser.error("Check the TRAXIS API and TRAXIS_INGEST_TOKEN.")
            except httpx.RequestError:
                pass
            remaining = deadline - monotonic()
            if remaining <= 0:
                parser.error(failure)
            sleep(min(1, remaining))
    cv2.setNumThreads(1)
    models = load_models()
    SPOOL.mkdir(parents=True, exist_ok=True)
    cancelled = Event()
    snapshot = {}
    active = {}
    Thread(target=get_config, args=(args.api, token, cancelled, snapshot), daemon=True).start()
    Thread(target=connection_tests, args=(args.api, token, cancelled), daemon=True).start()
    queue = UploadQueue(SPOOL)
    for task in (heartbeat, uploader):
        Thread(target=task, args=(args.api, token, cancelled, queue), daemon=True).start()
    print("Camera worker ready. Start and test cameras from Settings.", flush=True)
    try:
        while not cancelled.wait(.02):
            configs = snapshot.get("cameras", [])
            desired = {entry["id"]: entry for entry in configs if entry["mode"] != "stopped"}
            for key, runtime in list(active.items()):
                if key not in desired or desired[key]["revision"] != runtime.config["revision"]:
                    runtime.stop.set()
                    runtime.flush()
                    del active[key]
            for key, entry in desired.items():
                if key not in active:
                    active[key] = CameraRun(entry, args.api, token)
            # Each pass services each camera at most once. An empty slot never blocks another camera.
            for runtime in active.values():
                runtime.step(models)
    except KeyboardInterrupt:
        pass
    finally:
        cancelled.set()
        for runtime in active.values():
            runtime.stop.set()
            runtime.flush()


if __name__ == "__main__":
    main()
