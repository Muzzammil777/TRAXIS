"""Check versioned calibration and the availability and coverage views."""
from datetime import datetime, timedelta, timezone
import json
import os
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep

import httpx
from playwright.sync_api import expect, sync_playwright

from check_milestone3 import API, ROOT, UI, auth, browser_options, database, get, jpeg, post, server

BOUNDARY = [[78.02, 10.94], [78.06, 10.94], [78.06, 10.98], [78.02, 10.98]]
COVERAGE = [[78.02, 10.94], [78.04, 10.94], [78.04, 10.98], [78.02, 10.98]]


def test_api(client):
    west = post(client, "locations", "admin", {"name": "Fictional west"})
    east = post(client, "locations", "admin", {"name": "Fictional east"})
    camera = post(client, "cameras", "admin", {
        "name": "Calibration fixture", "source_type": "mjpeg", "source_ref": "PHONE",
        "location_id": west["id"], "start": True,
    })
    path = f"cameras/{camera['id']}/calibration"
    config = {"expected_camera_revision": camera["revision"], "coverage": COVERAGE, "coverage_verified": True,
              "focus_detection": True,
              "roi": [[.1, .2], [.8, .2], [.8, .9], [.1, .9]], "crossing": [[.2, .5], [.7, .5]]}
    assert client.post(path, headers=auth("view"), json=config).status_code == 401
    assert client.post(path, headers=auth("admin"), json=dict(config, roi=None)).status_code == 422
    assert client.post(path, headers=auth("admin"), json=dict(config, crossing=[[.5, .5], [.5, .5]])).status_code == 422
    revision = post(client, path, "admin", config)["camera_revision"]
    assert client.post(path, headers=auth("admin"), json=config).status_code == 409
    agent = next(row for row in get(client, "agent/cameras", "ingest") if row["id"] == camera["id"])
    assert agent["calibration"]["roi"] == config["roi"]
    assert agent["calibration"]["focus_detection"] is True
    deadline = monotonic() + 15
    samples = []
    while monotonic() < deadline:
        stamp = datetime.now(timezone.utc).isoformat()
        fields = {"revision": revision, "run_id": "a" * 32, "status": "running", "sequence": 1, "frame_at": stamp,
                  "frame_age_ms": 20, "processed": 1, "dropped": 0, "elapsed_s": 1, "rate_hz": 1,
                  "quality": {"mean_brightness": 65., "sharpness": 81., "highlight_fraction": 0.,
                              "low_light_fraction": .1, "unchanged_seconds": 0.}}
        response = client.post(f"agent/cameras/{camera['id']}/preview", headers=auth("ingest"),
                               files={"telemetry": (None, json.dumps(fields)), "image": ("test.jpg", jpeg(), "image/jpeg")})
        response.raise_for_status()
        samples = get(client, f"cameras/{camera['id']}/quality", "view")["samples"]
        if any(sample["status"] == "running" for sample in samples):
            break
        sleep(.5)
    latest = samples[-1]
    assert latest["diagnostics"]["quality"]["mean_brightness"] == 65.
    after_sample = (datetime.fromisoformat(latest["sampled_at"]) + timedelta(milliseconds=1)).isoformat()
    live = post(client, "coverage", "view", {"boundary": BOUNDARY})
    assert {cell["status"] for cell in live["cells"]} == {"covered", "blind_spot"}
    post(client, f"cameras/{camera['id']}/mode", "admin", {"mode": "stopped"})
    outage = post(client, "coverage", "view", {"boundary": BOUNDARY})
    assert {cell["status"] for cell in outage["cells"]} == {"outage", "blind_spot"}
    post(client, f"cameras/{camera['id']}/details", "admin",
         {"name": "Relocated calibration fixture", "location_id": east["id"]})
    moved = post(client, "coverage", "view", {"boundary": BOUNDARY})
    assert not moved["sources"]
    historical = post(client, "coverage", "view", {"boundary": BOUNDARY, "at": after_sample})
    assert {cell["status"] for cell in historical["cells"]} == {"covered", "blind_spot"}


def test_ui(page):
    page.goto(UI)
    page.get_by_label("Evidence access token").fill("fixture-view")
    page.get_by_role("button", name="Unlock evidence").click()
    page.get_by_role("button", name="Camera intelligence", exact=True).click()
    page.get_by_role("combobox", name="Camera health feed").select_option(label="Relocated calibration fixture")
    expect(page.get_by_text("65.0 / 255", exact=True)).to_be_visible()
    page.get_by_label("Monitoring boundary", exact=False).fill("\n".join(", ".join(map(str, point)) for point in BOUNDARY))
    page.get_by_role("button", name="Inspect coverage").click()
    expect(page.get_by_text("No configured coverage · 400 cells")).to_be_visible()
    page.get_by_role("button", name="Settings", exact=True).click()
    page.get_by_label("Administrator access token").fill("fixture-admin")
    page.get_by_role("button", name="Unlock", exact=True).click()
    page.get_by_text("Calibrate camera", exact=True).click()
    page.get_by_label("Heading (degrees)").fill("90")
    focus = page.get_by_role("checkbox", name="Focus detection on this region")
    expect(focus).to_be_disabled()
    expect(focus).not_to_be_checked()
    for x, y in [(.36, .4), (.64, .4), (.64, .68), (.36, .68)]:
        page.get_by_label("Point X").fill(str(x))
        page.get_by_label("Point Y").fill(str(y))
        page.get_by_role("button", name="Add calibration point").click()
    focus.check()
    page.get_by_label("Coverage polygon", exact=False).fill("\n".join(", ".join(map(str, point)) for point in COVERAGE))
    page.get_by_role("button", name="Save calibration").click()
    expect(page.get_by_text("Calibration saved. The worker will reload this camera.")).to_be_visible()
    page.get_by_role("button", name="Clear region").click()
    expect(focus).not_to_be_checked()
    expect(focus).to_be_disabled()
    page.get_by_text("Calibrate camera", exact=True).click()
    page.get_by_text("Calibrate camera", exact=True).click()
    expect(focus).to_be_checked()


def main():
    backend = [sys.executable, str(ROOT / "scripts/check_milestone3.py"), "--server"]
    frontend = ["node", "node_modules/vite/bin/vite.js", "--host", "127.0.0.1", "--port", "5174", "--strictPort"]
    with TemporaryDirectory(prefix="traxis-camera-intelligence-") as evidence, database(evidence) as env:
        env["TRAXIS_CAMERA_INTELLIGENCE"] = "1"
        with server(backend, ROOT, env, API + "/api/health"), server(frontend, ROOT / "frontend", env, UI):
            with httpx.Client(base_url=API + "/api/", timeout=15) as client, sync_playwright() as playwright:
                test_api(client)
                browser = playwright.chromium.launch(**browser_options(), headless=True)
                page = browser.new_page()
                page.route("**/*", lambda route: route.continue_() if route.request.url.startswith((UI + "/", API + "/"))
                           else route.abort())
                test_ui(page)
                browser.close()
    print("Calibration revision, worker configuration, health history, coverage gaps and relocation passed.")


if __name__ == "__main__":
    main()
