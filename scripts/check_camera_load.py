"""Benchmark production camera readers and CPU models with isolated simulated MJPEG feeds."""

import argparse
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic, sleep

import httpx

from check_milestone3 import ROOT, auth, database, get, post, server, stop_process
from measure_feeds import measure


@contextmanager
def simulated_feeds(frames):
    stopped = Event()
    disconnected = Event()

    class Feed(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            index = int(self.path.removeprefix("/"))
            if index == 0 and disconnected.is_set():
                self.send_error(503)
                return
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.end_headers()
            position = index * 9
            try:
                while not stopped.is_set() and not (index == 0 and disconnected.is_set()):
                    frame = frames[position % len(frames)]
                    self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + frame + b"\r\n")
                    position += 1
                    stopped.wait(.2)
            except OSError:
                pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Feed) as fixture:
        thread = Thread(target=fixture.serve_forever, daemon=True)
        thread.start()
        try:
            yield fixture.server_port, disconnected
        finally:
            stopped.set()
            fixture.shutdown()
            thread.join()


def extract_frames(python, clip, target):
    program = """
import cv2
from pathlib import Path
import sys
video = cv2.VideoCapture(sys.argv[1])
try:
    for index in range(330):
        ok, image = video.read()
        if not ok:
            break
        if index % 3 == 0:
            height, width = image.shape[:2]
            if width > 640:
                image = cv2.resize(image, (640, round(height * 640 / width)))
            cv2.imwrite(str(Path(sys.argv[2]) / f'{index:03}.jpg'), image)
finally:
    video.release()
"""
    subprocess.run([str(python), "-c", program, str(clip), str(target)], cwd=ROOT, check=True)
    frames = [item.read_bytes() for item in sorted(target.glob("*.jpg"))]
    if len(frames) < 2:
        raise RuntimeError("Supply a clip with multiple decodable frames.")
    return frames


def ready(client, ids, worker, log):
    until = monotonic() + 120
    while monotonic() < until and worker.poll() is None:
        rows = {row["id"]: row for row in get(client, "operations", "view")}
        if all(rows[key]["status"] == "running" and rows[key].get("processed", 0) >= 2 for key in ids):
            return
        sleep(.5)
    raise RuntimeError(f"Camera worker did not start all feeds. See {log}.")


def interrupt_check(client, ids, disconnected):
    start = {row["id"]: row for row in get(client, "operations", "view")}
    disconnected.set()
    try:
        until = monotonic() + 18
        while monotonic() < until:
            rows = {row["id"]: row for row in get(client, "operations", "view")}
            if (rows[ids[0]]["status"] == "stale" and rows[ids[0]].get("reason") == "no_frame" and
                all(rows[key]["sequence"] > start[key]["sequence"] and
                    rows[key]["processed"] > start[key]["processed"] for key in ids[1:])):
                break
            sleep(.35)
        else:
            raise AssertionError("A disconnected camera was not marked stale or another feed stalled.")
        interrupted = rows[ids[0]]
    finally:
        disconnected.clear()
    restored = monotonic()
    while monotonic() - restored < 18:
        rows = {row["id"]: row for row in get(client, "operations", "view")}
        camera = rows[ids[0]]
        if camera["status"] == "running" and not camera.get("reason") and camera["processed"] > interrupted["processed"]:
            assert camera["run_id"] == start[ids[0]]["run_id"]
            return round(monotonic() - restored, 2)
        sleep(.35)
    raise AssertionError("The interrupted camera did not reconnect independently.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clip", default="first.mp4")
    parser.add_argument("--two-seconds", type=int, default=1800)
    parser.add_argument("--four-seconds", type=int, default=60)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--calibrated", action="store_true", help="Exercise a normalized frame region and crossing line.")
    args = parser.parse_args()
    clip_dir = ROOT / "data/clips"
    clip = (clip_dir / args.clip).resolve()
    if not clip.is_relative_to(clip_dir) or not clip.is_file() or min(args.two_seconds, args.four_seconds) < 1:
        parser.error("Supply a clip under data/clips and positive run durations.")
    python = ROOT / (".venv-models/Scripts/python.exe" if os.name == "nt" else ".venv-models/bin/python")
    if not python.is_file():
        parser.error(f"Install the laptop dependencies in {python.parent.parent}.")
    log = args.output.with_suffix(".worker.log")
    port = "8004"
    url = f"http://127.0.0.1:{port}"
    backend = [sys.executable, str(ROOT / "scripts/check_milestone3.py"), "--server"]
    with TemporaryDirectory(prefix="traxis-load-") as workdir:
        work = Path(workdir)
        frames = extract_frames(python, clip, work)
        with simulated_feeds(frames) as (stream_port, disconnected), database(workdir) as env:
            env.update(TRAXIS_TEST_API_PORT=port, TRAXIS_CAMERA_SPOOL=str(work / "spool"))
            with server(backend, ROOT, env, url + "/api/health"), log.open("w", encoding="utf-8") as output:
                worker = subprocess.Popen([str(python), "laptop/camera_worker.py", "--api", url], cwd=ROOT,
                                          stdout=output, stderr=subprocess.STDOUT, env=env)
                try:
                    with httpx.Client(base_url=url + "/api/", timeout=6) as client:
                        place = post(client, "locations", "admin", {"name": "Fixture campus"})["id"]
                        ids = [post(client, "cameras", "admin", {
                            "name": f"SIMULATION {index + 1}", "location_id": place, "source_type": "mjpeg",
                            "source_ref": f"http://127.0.0.1:{stream_port}/{index}",
                        })["id"] for index in range(4)]
                        if args.calibrated:
                            for camera in ids:
                                settings = get(client, f"cameras/{camera}/calibration", "admin")
                                post(client, f"cameras/{camera}/calibration", "admin", {
                                    "expected_camera_revision": settings["camera_revision"],
                                    "roi": [[0, 0], [1, 0], [1, 1], [0, 1]],
                                    "crossing": [[0, .65], [1, .65]],
                                })
                        reports = []
                        for active, seconds in ((ids[:2], args.two_seconds), (ids, args.four_seconds)):
                            for camera in active[len(reports) * 2:]:
                                post(client, f"cameras/{camera}/mode", "admin", {"mode": "running"})
                            ready(client, active, worker, log)
                            worker_status = get(client, "worker-status", "admin")
                            assert worker_status["status"] == "connected" and worker_status["queued_uploads"] >= 0
                            print(f"Measuring {len(active)} simulated MJPEG feeds for {seconds} seconds.", flush=True)
                            result = measure(client, auth("view"), active, seconds)
                            result["source_mode"] = "SIMULATION, locally served looping clip over MJPEG"
                            reports.append(result)
                            args.output.write_text(json.dumps(reports, indent=2) + "\n", encoding="utf-8")
                            result["reconnect_s"] = interrupt_check(client, active, disconnected)
                            args.output.write_text(json.dumps(reports, indent=2) + "\n", encoding="utf-8")
                            print(json.dumps(result), flush=True)
                        assert get(client, "sightings", "view")[0]["id"] > 1
                        if not all(result["continuous"] and result["reconnect_s"] <= 10 for result in reports):
                            raise SystemExit(f"One or more measurement windows failed continuity. See {args.output}.")
                finally:
                    stop_process(worker)


if __name__ == "__main__":
    main()
