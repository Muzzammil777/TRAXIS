"""Verify classification, minimum group size, and health in the isolated Traffic view."""

from datetime import datetime, timedelta
import json
import sys
from tempfile import TemporaryDirectory

import httpx
from playwright.sync_api import expect, sync_playwright
import psycopg

from check_milestone3 import ROOT, auth, browser_options, database, jpeg, post, server

API = "http://127.0.0.1:8008"
UI = "http://127.0.0.1:5178"
START = "2026-02-10T10:00:00Z"
END = "2026-02-10T10:10:00Z"


def sighting(client, camera, tag, plate, time, category):
    metadata = {"camera": camera["name"], "camera_id": camera["id"], "clip_sha256": f"{tag:064x}",
                "first_frame": 1, "track_id": 1, "timestamp_ms": 0, "passage_start_ms": 0, "frame_count": 2,
                "captured_at": time, "raw_ocr": plate, "read_status": "readable", "ocr_confidence": .92,
                "vehicle_category": category}
    response = client.post("sightings", headers=auth("ingest"), data={"metadata": json.dumps(metadata)},
                           files={"vehicle": ("car.jpg", jpeg(), "image/jpeg"), "plate": ("plate.jpg", jpeg(), "image/jpeg")})
    response.raise_for_status()
    return response.json()["id"]


def seed(client, db):
    locations = [post(client, "locations", "admin",
                      {"name": name, "longitude": 78.06 + index * .01, "latitude": 10.96 + index * .012})
                 for index, name in enumerate(("Fixture campus", "Fixture library", "Fixture park"))]
    a, b, c = [post(client, "cameras", "admin", {
        "name": f"Fixture {letter}", "source_type": "mjpeg", "source_ref": "PHONE", "location_id": location["id"],
    }) for letter, location in zip("ABC", locations)]
    for origin, destination in ((a, b), (a, c)):
        post(client, "camera-links", "admin", {"from_camera_id": origin["id"], "to_camera_id": destination["id"]})

    beginning = datetime.fromisoformat(START)
    for index in range(3):
        for slot, camera in enumerate((a, b)):
            sighting(client, camera, 1500 + index * 2 + slot, f"FIXTURE{index}",
                     (beginning + timedelta(seconds=index * 12 + slot * 120)).isoformat(), "car")
    for index in range(3):
        earlier = beginning - timedelta(days=7, seconds=index)
        for slot, camera in enumerate((a, b)):
            sighting(client, camera, 1520 + index * 2 + slot, f"FIXTUREP{index}",
                     (earlier + timedelta(seconds=10 + slot * 40)).isoformat(), "car")
    for slot, camera in enumerate((a, c)):
        sighting(client, camera, 1550 + slot, "FIXTUREPRIVATE",
                 (beginning + timedelta(seconds=slot * 90)).isoformat(), "bus")
    for seconds, status, counters in ((0, "running", (5, 2)), (10, "running", (8, 3)), (20, "unavailable", (8, 3))):
        db.execute("""
            INSERT INTO traxis.camera_availability(camera_id,sampled_at,status,diagnostics)
            VALUES (%s,%s,%s,%s::jsonb)
        """, (a["id"], beginning + timedelta(seconds=seconds), status,
              json.dumps({"run_id": "fixture", "crossings_into": counters[0], "crossings_out": counters[1]})))


def check_api(client):
    params = {"start": START, "end": END, "mode": "live"}
    assert client.get("traffic/analytics", params=params).status_code == 401
    response = client.get("traffic/analytics", headers=auth("view"), params=params)
    response.raise_for_status()
    report = response.json()
    assert report["categories"] == [{"category": "bus", "passages": 2}, {"category": "car", "passages": 6}]
    assert report["transitions"] == [
        {"origin": "Fixture A", "destination": "Fixture B", "pairs": 3, "median_seconds": 120.0, "p90_seconds": 120.0,
         "previous_median_seconds": 40.0, "possible_delay": True}
    ]
    camera = next(row for row in report["availability"] if row["name"] == "Fixture A")
    assert (camera["running"], camera["interrupted"], camera["unknown"], camera["entered"], camera["exited"]) == (2, 1, 57, 3, 1)
    assert "FIXTUREPRIVATE" not in response.text


def check_ui(page):
    page.goto(UI)
    page.get_by_label("Evidence access token").fill("fixture-view")
    page.get_by_role("button", name="Unlock evidence").click()
    page.get_by_role("button", name="Traffic", exact=True).click()
    page.get_by_label("From", exact=True).fill("2026-02-10T10:00")
    page.get_by_label("To", exact=True).fill("2026-02-10T10:10")
    page.get_by_role("button", name="Apply filters").click()
    page.get_by_text("Traffic patterns and coverage", exact=True).click()
    expect(page.get_by_text("Fixture A → Fixture B", exact=True)).to_be_visible()
    expect(page.get_by_text("3 in · 1 out", exact=False)).to_be_visible()
    expect(page.get_by_text("Possible delay", exact=False)).to_be_visible()
    page.get_by_role("button", name="Show geographic heatmap").click()
    heatmap = page.get_by_role("figure", name="Geographic passage volume")
    expect(heatmap.get_by_role("status")).to_contain_text("Color intensity represents saved passages", timeout=20000)
    expect(heatmap.locator("canvas")).to_be_visible()


def main():
    backend = [sys.executable, str(ROOT / "scripts/check_milestone3.py"), "--server"]
    frontend = ["node", "node_modules/vite/bin/vite.js", "--host", "127.0.0.1", "--port", "5178", "--strictPort"]
    with TemporaryDirectory(prefix="traxis-traffic-insights-") as evidence, database(evidence) as env:
        map_url = UI + "/fixture-style.json"
        env.update(VITE_API_URL=API, TRAXIS_FRONTEND_ORIGIN=UI, TRAXIS_TEST_API_PORT="8008",
                   VITE_CASE_MAP_STYLE_URL=map_url)
        with server(backend, ROOT, env, API + "/api/health"), server(frontend, ROOT / "frontend", env, UI):
            with httpx.Client(base_url=API + "/api/", timeout=15) as client, sync_playwright() as playwright:
                with psycopg.connect(env["DATABASE_URL"], autocommit=True) as db:
                    seed(client, db)
                check_api(client)
                browser = playwright.chromium.launch(**browser_options(), headless=True)
                page = browser.new_page(timezone_id="UTC")
                def route_fixture(route):
                    if route.request.url == map_url:
                        route.fulfill(status=200, content_type="application/json", json={"version": 8, "sources": {}, "layers": [
                            {"id": "background", "type": "background", "paint": {"background-color": "#101820"}},
                        ]})
                    elif route.request.url.startswith((UI + "/", API + "/")):
                        route.continue_()
                    else:
                        route.abort()

                page.route("**/*", route_fixture)
                check_ui(page)
                browser.close()
    print("Traffic classification, outage accounting, and aggregate transitions passed.")


if __name__ == "__main__":
    main()
