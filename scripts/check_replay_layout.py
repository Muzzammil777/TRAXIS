"""Run the installed laptop worker on the A–D recordings in an isolated app."""

import argparse
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep

import httpx
from playwright.sync_api import expect, sync_playwright

from check_milestone3 import (
    ROOT,
    auth,
    database,
    get,
    post,
    server,
    stop_process,
    launch_fixture_browser,
)


API = "http://127.0.0.1:8003"
UI = "http://127.0.0.1:5175"
CLIPS = (
    ("Camera A", "North Gate", "cam-a-clear.mp4", "10:00:00"),
    ("Camera B", "East Gate", "cam-b-same-vehicle.mp4", "10:04:02"),
    ("Camera C", "Parking Entrance", "cam-c-near-match.mp4", "10:08:00"),
    ("Camera D", "Service Gate", "cam-d-unreadable.mp4", "10:12:00"),
)


def register(client):
    cameras = []
    for name, place, clip, recorded in CLIPS:
        if not (ROOT / "data/clips" / clip).is_file():
            raise FileNotFoundError(f"Put {clip} in data/clips.")
        location = post(client, "locations", "admin", {"name": place})
        cameras.append(post(client, "cameras", "admin", {
            "name": name, "location_id": location["id"], "source_type": "replay", "source_ref": clip,
            "recording_started_at": f"2026-02-09T{recorded}+05:30",
        }))
    return cameras


def check_wall(page, cameras, client, output):
    page.goto(UI)
    page.wait_for_load_state("networkidle")
    page.get_by_label("Evidence access token").fill("fixture-view")
    page.get_by_role("button", name="Unlock evidence").click()
    queue = page.get_by_role("complementary", name="Incidents")
    expect(queue).to_be_visible()
    for camera in cameras:
        post(client, f"cameras/{camera['id']}/mode", "admin", {"mode": "running"})
    boxes = []
    for camera in cameras:
        tile = page.get_by_role("region", name=camera["name"], exact=True)
        expect(tile.get_by_text("REPLAY", exact=True)).to_be_visible()
        expect(tile.get_by_role("img")).to_be_visible(timeout=30_000)
        boxes.append(tile.bounding_box())
    a, b, c, d = boxes
    queue_box = queue.bounding_box()
    if output:
        page.screenshot(path=output / "operations-replay.png")
    assert abs(a["y"] - b["y"]) < 2 and abs(c["y"] - d["y"]) < 2 and c["y"] > a["y"]
    assert abs(a["x"] - c["x"]) < 2 and abs(b["x"] - d["x"]) < 2 and b["x"] > a["x"]
    assert queue_box["x"] > b["x"] and d["y"] + d["height"] <= 768, (boxes, queue_box)
    assert page.evaluate("document.documentElement.scrollWidth") == 1366
    print("Actual replay previews passed the 1366×768 2×2 wall and incident queue layout check.", flush=True)


def collect(client, spool, cameras):
    end = monotonic() + 80
    while monotonic() < end:
        states = get(client, "operations", "view")
        if (len(states) == len(cameras) and all(row["status"] == "ended" and row["processed"] > 0 for row in states)
                and not list(spool.glob("*.zip")) and not list(spool.glob("*.part"))):
            sleep(2)
            if not list(spool.glob("*.zip")) and not list(spool.glob("*.part")):
                break
        sleep(.7)
    else:
        raise AssertionError("The replay worker did not finish all sources and drain its uploads.")
    assert not list(spool.glob("*.rejected"))
    params = {"start": "2026-02-09T10:00:00+05:30", "end": "2026-02-09T10:13:00+05:30", "mode": "replay"}
    report = client.get("traffic", headers=auth("view"), params=params)
    report.raise_for_status()
    data = report.json()
    raw = {}
    for camera in cameras:
        reply = client.get("traffic/sightings", headers=auth("view"), params=dict(params, camera_id=camera["id"]))
        reply.raise_for_status()
        raw[camera["name"]] = {row["normalized_plate"] for row in reply.json()["items"]
                                if row["read_status"] == "readable"}
    print(json.dumps({"real_ocr_totals": data["totals"], "cameras": data["cameras"],
                      "a_b_share_readable_plate": bool(raw["Camera A"] & raw["Camera B"]),
                      "c_readable_plate_one_character_apart": any(
                          len(x) == len(y) and sum(a != b for a, b in zip(x, y)) == 1
                          for x in raw["Camera A"] for y in raw["Camera C"]
                      )}, indent=2), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    backend = [sys.executable, str(ROOT / "scripts/check_milestone3.py"), "--server"]
    frontend = ["node", "node_modules/vite/bin/vite.js", "--host", "127.0.0.1", "--port", "5175", "--strictPort"]
    model_python = ROOT / ".venv-models/Scripts/python.exe"
    with TemporaryDirectory(prefix="traxis-replays-") as evidence, database(evidence) as env:
        spool = Path(evidence) / "spool"
        env.update(TRAXIS_TEST_API_PORT="8003", TRAXIS_FRONTEND_ORIGIN=UI, VITE_API_URL=API, TRAXIS_CAMERA_SPOOL=str(spool))
        with server(backend, ROOT, env, API + "/api/health"), server(frontend, ROOT / "frontend", env, UI):
            with httpx.Client(base_url=API + "/api/", timeout=15) as client:
                cameras = register(client)
                worker = subprocess.Popen([str(model_python), "-u", "laptop/camera_worker.py", "--api", API], cwd=ROOT, env=env)
                try:
                    with sync_playwright() as playwright:
                        browser = launch_fixture_browser(playwright)
                        page = browser.new_page(timezone_id="Asia/Kolkata", viewport={"width": 1366, "height": 768})
                        check_wall(page, cameras, client, args.screenshots)
                        browser.close()
                    collect(client, spool, cameras)
                finally:
                    stop_process(worker)


if __name__ == "__main__":
    main()
