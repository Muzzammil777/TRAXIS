"""Exercise guarded parking estimates and a synthetic weekly traffic baseline."""

from datetime import datetime, timedelta, timezone
import json
import sys
from tempfile import TemporaryDirectory

import httpx
from playwright.sync_api import expect, sync_playwright
import psycopg

from check_milestone3 import ROOT, auth, browser_options, database, get, ingest, post, server

API = "http://127.0.0.1:8011"
UI = "http://127.0.0.1:5181"
ANCHOR = datetime(2026, 2, 28, 10, 30, tzinfo=timezone.utc)


def sample(db, camera, at, metrics, status="running"):
    db.execute("""
        INSERT INTO traxis.camera_availability(camera_id,sampled_at,status,diagnostics) VALUES(%s,%s,%s,%s::jsonb)
    """, (camera, at, status, json.dumps(metrics)))


def exercise(client, db):
    place = post(client, "locations", "admin", {"name": "Fictional parking area"})
    camera = post(client, "cameras", "admin", {
        "name": "Fixture gate", "location_id": place["id"], "source_type": "mjpeg", "source_ref": "PHONE", "start": True,
    })
    before = {"name": "Fixture lot", "capacity": 100, "occupied": 20, "camera_ids": [camera["id"]], "gates_verified": True}
    assert client.post("admin/parking", headers=auth("view"), json=before).status_code == 401
    assert client.post("admin/parking", headers=auth("admin"), json=before).status_code == 409
    rev = post(client, f"cameras/{camera['id']}/calibration", "admin", {
        "expected_camera_revision": camera["revision"], "crossing": [[0,.5],[1,.5]],
    })["camera_revision"]
    metrics = {"run_id": "fixture", "revision": rev, "crossings_into": 15, "crossings_out": 5}
    now = datetime.now(timezone.utc)
    sample(db, camera["id"], now - timedelta(seconds=5), metrics)
    post(client, "admin/parking", "admin", before)
    sample(db, camera["id"], now - timedelta(seconds=2), dict(metrics, crossings_into=20, crossings_out=7))
    lot = get(client, "traffic/parking", "view")[0]
    assert lot["estimated_occupied"] == 23 and lot["available_spaces"] == 77
    sample(db, camera["id"], now - timedelta(seconds=1), metrics, status="unavailable")
    assert get(client, "traffic/parking", "view")[0]["available_spaces"] is None
    estimate_path = f"traffic/forecast?after={ANCHOR.isoformat().replace('+', '%2B')}"
    assert get(client, estimate_path, "view")["estimate"] is None
    target = ANCHOR.replace(minute=0) + timedelta(hours=1)
    for week, total in enumerate((2, 4, 6), start=1):
        start = target - timedelta(days=7 * week)
        db.execute("""
            INSERT INTO traxis.camera_availability(camera_id,sampled_at,status,diagnostics)
            SELECT %s, %s + i * interval '10 seconds', 'running', '{}'::jsonb
            FROM generate_series(0,359) AS i
        """, (camera["id"], start))
        for index in range(total):
            ingest(client, camera, 3100 + 10 * week + index, f"FIXTUREW{week}N{index}", 0,
                   captured_at=(start + timedelta(seconds=index * 30)).isoformat())
    baseline = get(client, estimate_path, "view")
    assert baseline == {"slot": target.isoformat(), "weeks": 3, "estimate": 4, "low": 2, "high": 6,
                        "method": "weekly seasonal mean"}


def check_ui(page):
    page.goto(UI)
    page.get_by_label("Evidence access token").fill("fixture-view")
    page.get_by_role("button", name="Unlock evidence").click()
    page.get_by_role("button", name="Traffic", exact=True).click()
    page.get_by_label("From", exact=True).fill("2026-02-28T10:00")
    page.get_by_label("To", exact=True).fill("2026-02-28T10:30")
    page.get_by_role("button", name="Apply filters").click()
    page.get_by_role("button", name="Load parking and forecast").click()
    expect(page.get_by_text("4 expected passages", exact=False)).to_be_visible()
    expect(page.get_by_text("Estimate unavailable.", exact=False)).to_be_visible()


def main():
    backend = [sys.executable, str(ROOT / "scripts/check_milestone3.py"), "--server"]
    frontend = ["node", "node_modules/vite/bin/vite.js", "--host", "127.0.0.1", "--port", "5181", "--strictPort"]
    with TemporaryDirectory(prefix="traxis-traffic-estimates-") as evidence, database(evidence) as env:
        env.update(VITE_API_URL=API, TRAXIS_FRONTEND_ORIGIN=UI, TRAXIS_TEST_API_PORT="8011")
        with server(backend, ROOT, env, API + "/api/health"), server(frontend, ROOT / "frontend", env, UI):
            with httpx.Client(base_url=API + "/api/", timeout=15) as client, sync_playwright() as playwright:
                with psycopg.connect(env["DATABASE_URL"], autocommit=True) as db:
                    exercise(client, db)
                browser = playwright.chromium.launch(**browser_options(), headless=True)
                page = browser.new_page(timezone_id="UTC")
                page.route("**/*", lambda route: route.continue_() if route.request.url.startswith((UI + "/", API + "/"))
                           else route.abort())
                check_ui(page)
                browser.close()
    print("Parking rejects an interrupted gate and the weekly baseline uses three comparable fixture weeks.")


if __name__ == "__main__":
    main()
