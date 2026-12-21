"""Exercise Milestone 3 through its HTTP API and Windows browser."""

from contextlib import contextmanager
from io import BytesIO
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from uuid import uuid4

import httpx
from PIL import Image
from playwright.sync_api import expect, sync_playwright
import psycopg
from psycopg import sql


ROOT = Path(__file__).resolve().parents[1]
API = "http://127.0.0.1:8002"
UI = "http://127.0.0.1:5174"
LEGACY_LOCATION = "Original reported location fixture"
REPORTED_LOCATION = "Fixture library"
POSTGRES_PORT = int(os.getenv("TRAXIS_TEST_POSTGRES_PORT", "55432"))
LOCAL_POSTGRES = f"host=127.0.0.1 port={POSTGRES_PORT} user=traxis_test sslmode=require"


def browser_options():
    if executable := os.getenv("TRAXIS_TEST_CHROMIUM"):
        return {"executable_path": executable}
    return {"channel": "msedge"} if os.name == "nt" else {}


def auth(role):
    return {"Authorization": f"Bearer fixture-{role}"}


def run_server():
    sys.path.insert(0, str(ROOT / "backend"))
    from traxis.api import app
    from traxis.storage import EvidenceStore
    import uvicorn

    class FixtureStore(EvidenceStore):
        def check_private_bucket(self):
            pass

        def upload(self, path, content):
            target = Path(os.environ["TRAXIS_TEST_EVIDENCE"]) / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)

        def download(self, path):
            return (Path(os.environ["TRAXIS_TEST_EVIDENCE"]) / path).read_bytes()

    from traxis import api
    api.EvidenceStore = FixtureStore
    uvicorn.run(app, host="127.0.0.1", port=int(os.getenv("TRAXIS_TEST_API_PORT", "8002")), access_log=False)


def stop_process(proc):
    if proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill.exe", "/PID", str(proc.pid), "/T", "/F"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    else:
        proc.terminate()
    proc.wait(timeout=15)


@contextmanager
def server(command, cwd, env, url):
    target = httpx.URL(url)
    if target.host != '127.0.0.1':
        raise ValueError('Fixture servers must use loopback.')
    with socket.socket() as probe:
        if probe.connect_ex((target.host, target.port)) == 0:
            raise RuntimeError(f"Fixture port {target.port} is already occupied.")
    proc = subprocess.Popen(command, cwd=cwd, env=env)
    try:
        deadline = monotonic() + 35
        while monotonic() < deadline and proc.poll() is None:
            try:
                if httpx.get(url, timeout=1).is_success:
                    break
            except httpx.RequestError:
                sleep(.25)
        else:
            raise RuntimeError(f"Test server unavailable at {url}.")
        yield
    finally:
        stop_process(proc)


@contextmanager
def database(evidence):
    name = "traxis_m3_" + uuid4().hex[:10]
    with psycopg.connect("dbname=postgres " + LOCAL_POSTGRES, autocommit=True) as connection:
        for role in ("anon", "authenticated"):
            if not connection.execute("select 1 from pg_roles where rolname=%s", (role,)).fetchone():
                connection.execute(sql.SQL("create role {} nologin").format(sql.Identifier(role)))
        connection.execute(sql.SQL("create database {}").format(sql.Identifier(name)))
    try:
        settings = dict(os.environ, DATABASE_URL=f"postgresql://traxis_test@127.0.0.1:{POSTGRES_PORT}/{name}?sslmode=require",
                        SUPABASE_URL="https://fixture.invalid", SUPABASE_STORAGE_BUCKET="fixture",
                        SUPABASE_SECRET_KEY="fixture-storage", TRAXIS_FRONTEND_ORIGIN=UI, VITE_API_URL=API,
                        TRAXIS_REVIEWER_NAME="Fixture operator", TRAXIS_TEST_EVIDENCE=evidence,
                        TRAXIS_RESEND_API_KEY="")
        settings.update({f"TRAXIS_{role.upper()}_TOKEN": f"fixture-{role}"
                         for role in ("admin", "case", "ingest", "review", "view")})

        def migrate(revision):
            subprocess.run([sys.executable, "-m", "alembic", "upgrade", revision], cwd=ROOT / "backend",
                           env=settings, check=True)

        migrate("0003_camera_deletion")
        with psycopg.connect(f"dbname={name} " + LOCAL_POSTGRES) as connection:
            for plate, location in (("BASE1", "Earlier report fixture"), ("BASE-2", LEGACY_LOCATION)):
                connection.execute("""
                    insert into traxis.missing_cases
                    (plate,vehicle_description,reported_at,last_known_location,owner_contact)
                    values (%s,'Fixture vehicle','2026-12-03T09:00:00+05:30',%s,'fixture@example.test')
                """, (plate, location))
            connection.execute("""
                insert into traxis.sightings
                (passage_key,payload_hash,camera,clip_sha256,passage_start_ms,timestamp_ms,frame_count,raw_ocr,
                 normalized_plate,read_status,vehicle_path)
                values ('legacy-key','legacy-hash','Legacy Camera','legacy-clip',0,0,1,'base - 2','BASE2',
                        'readable','legacy/vehicle.jpg')
            """)
        legacy = Path(evidence) / "legacy/vehicle.jpg"
        legacy.parent.mkdir()
        legacy.write_bytes(jpeg())
        if os.getenv("TRAXIS_TEST_PGVECTOR") == "1":
            with psycopg.connect(f"dbname={name} " + LOCAL_POSTGRES) as connection:
                connection.execute("CREATE EXTENSION vector")
        migrate("head")
        yield settings
    finally:
        with psycopg.connect("dbname=postgres " + LOCAL_POSTGRES, autocommit=True) as connection:
            connection.execute(sql.SQL("drop database {} with (force)").format(sql.Identifier(name)))


def jpeg():
    data = BytesIO()
    Image.new("RGB", (48, 32), "teal").save(data, "JPEG")
    return data.getvalue()


def get(client, path, role):
    response = client.get(path, headers=auth(role))
    response.raise_for_status()
    return response.json()


def post(client, path, role, data):
    response = client.post(path, headers=auth(role), json=data)
    response.raise_for_status()
    return response.json()


def ingest(client, camera, seed, reading, offset, captured_at=None, read_status="readable", *, images=None):
    metadata = dict(camera=camera["name"], camera_id=camera["id"], clip_sha256=f"{seed:064x}",
                    first_frame=1, track_id=1, timestamp_ms=offset, passage_start_ms=0, frame_count=3,
                    captured_at=captured_at, raw_ocr=reading, read_status=read_status)
    if images is None:
        images = {"vehicle": ("vehicle.jpg", jpeg(), "image/jpeg")}
        if reading:
            images["plate"] = ("plate.jpg", jpeg(), "image/jpeg")
    response = client.post("sightings", headers=auth("ingest"), data={"metadata": json.dumps(metadata)}, files=images)
    response.raise_for_status()
    return response.status_code, response.json()["id"]


def unlock_cases(page):
    page.get_by_role("button", name="Cases", exact=True).click()
    page.get_by_label("Case staff access token").fill("fixture-case")
    page.get_by_role("button", name="Unlock", exact=True).click()


def select_case(page, case_id):
    page.get_by_role("region", name="Saved cases").get_by_role("button", name=f"Case #{case_id} ", exact=False).click()
    expect(page.get_by_role("heading", name=f"Case #{case_id}", exact=True)).to_be_visible(timeout=20000)


def test_workflow(page, client):
    page.goto(UI)
    page.wait_for_load_state("networkidle")
    page.get_by_label("Evidence access token").fill("fixture-view")
    page.get_by_role("button", name="Unlock evidence").click()
    unlock_cases(page)
    select_case(page, 2)
    expect(page.locator("dt").get_by_text("Last reported location", exact=True)).to_be_visible()
    expect(page.get_by_text(LEGACY_LOCATION, exact=True)).to_be_visible()
    expect(page.get_by_text("No confirmed camera sighting yet", exact=True)).to_be_visible()
    assert client.get("sightings/1/evidence/vehicle", headers=auth("view")).content == jpeg()
    assert any(entry["case_id"] == 2 for entry in get(client, "watchlist", "review")["items"])

    page.get_by_text("Open a case", exact=True).click()
    page.get_by_label("Plate", exact=True).fill("test- 204")
    page.get_by_label("Vehicle description").fill("Isolated fixture hatchback")
    page.get_by_label("Reported time").fill("2026-12-03T09:00")
    page.get_by_label("Search from", exact=True).fill("2026-12-03T08:00")
    page.get_by_label("Search until", exact=True).fill("2026-12-03T09:00")
    page.get_by_label("Last reported location", exact=True).fill(REPORTED_LOCATION)
    page.get_by_label("Owner contact", exact=True).fill("fixture@example.test")
    page.get_by_role("checkbox").check()
    with page.expect_response(lambda reply: reply.url.endswith("/api/cases") and reply.request.method == "POST") as result:
        page.get_by_role("button", name="Open case").click()
    created = result.value.json()
    assert created["plate"] == "test- 204"
    case_id = created["id"]
    expect(page.get_by_text("No confirmed camera sighting yet", exact=True)).to_be_visible()

    def camera(label, start=None, live=False, coordinates=None):
        location = {"name": f"{label} location"}
        if coordinates:
            location.update(latitude=coordinates[0], longitude=coordinates[1])
        place = post(client, "locations", "admin", location)
        return post(client, "cameras", "admin", {"name": label, "location_id": place["id"],
                    "source_type": "mjpeg" if live else "replay", "source_ref": "PHONE" if live else "first.mp4",
                    "recording_started_at": start})

    north = camera("North Gate", "2026-12-03T10:14:00+05:30", coordinates=(10.95, 78.07))
    east = camera("East Gate", "2026-12-03T10:18:30+05:30", coordinates=(10.96, 78.11))
    untimed = camera("Untimed Replay")
    live = camera("Live Fixture", live=True)
    status, first = ingest(client, north, 1, " tESt -204 ", 8000)
    assert status == 201
    assert ingest(client, north, 1, " tESt -204 ", 8000) == (200, first)
    _, second = ingest(client, east, 1, "TEST204", 6000)
    assert first != second
    _, dismissed = ingest(client, north, 3, "TEST204", 10000)
    _, unknown = ingest(client, untimed, 4, "TEST204", 13000)
    _, unreadable = ingest(client, north, 5, "TEST204", 14000, read_status="unreadable")
    for plate, end in (("EXPIRED8", "2026-12-03T09:30:00+05:30"), ("FLAG7", "2026-12-03T11:00:00+05:30")):
        post(client, "watchlist", "review", dict(plate=plate, reason="Fixture flag", active_from="2026-12-03T09:00:00+05:30",
                                                active_until=end))
    _, expired = ingest(client, north, 6, "EXPIRED8", 15000)
    _, flagged = ingest(client, live, 7, "FLAG7", 0, captured_at="2026-12-03T10:19:01+05:30")
    pending = {item["sighting"]["id"]:item for item in get(client, "incidents", "view")["items"]}
    assert set(pending) == {first, second, dismissed, unknown, flagged}
    assert unreadable not in pending and expired not in pending and pending[flagged]["case_id"] is None
    assert get(client, f"cases/{case_id}", "case")["last_verified_sighting"] is None
    assert client.post(f"incidents/{pending[second]['id']}/decision", headers=auth("view"),
                       json={"status":"confirmed","reason":"Unauthorized fixture"}).status_code == 401
    assert client.get("watchlist", headers=auth("view")).status_code == 401
    assert client.get(f"cases/{case_id}", headers=auth("review")).status_code == 401

    page.get_by_role("button", name="Operations", exact=True).click()
    incidents = page.get_by_role("complementary", name="Incidents")
    incident_panel = page.get_by_role("region", name="Incident evidence")
    for index, sighting in enumerate((second, first, dismissed, unknown, flagged)):
        item = pending[sighting]
        camera_label = item["sighting"]["camera"]
        choices = incidents.get_by_role("button", name=f"{item['sighting']['normalized_plate']} {camera_label}", exact=False)
        if sighting in (first, dismissed):
            # Dismissed was uploaded after first, so its button precedes first's button.
            chooser = choices.last if sighting == first else choices.first
        else:
            chooser = choices.first
        chooser.click(timeout=20000)
        expect(incident_panel.get_by_role("heading", name=f"Incident #{item['id']}", exact=True)).to_be_visible()
        if index == 0:
            page.get_by_label("Review access token").fill("fixture-review")
            page.get_by_role("button", name="Unlock", exact=True).click()
            expect(incident_panel.get_by_role("img", name="License plate crop")).to_be_visible(timeout=20000)
        status = "Dismissed" if sighting == dismissed else "Confirmed"
        incident_panel.get_by_label("Decision reason").fill("Verified fixture" if status == "Confirmed" else "Dismissed fixture")
        incident_panel.get_by_role("button", name="Dismiss match" if status == "Dismissed" else "Confirm match").click()
        expect(incident_panel.get_by_text(status, exact=True)).to_be_visible(timeout=20000)
    page.get_by_label("Incident status").select_option("dismissed")
    expect(incidents.get_by_role("button", name="TEST204 North Gate", exact=False)).to_be_visible(timeout=20000)

    page.get_by_role("button", name="Cases", exact=True).click()
    select_case(page, case_id)
    details = get(client, f"cases/{case_id}", "case")
    assert details["last_known_location"] == REPORTED_LOCATION
    assert [entry["id"] for entry in details["timeline"]] == [first, second, unknown]
    assert details["timeline"][1]["elapsed_seconds"] == 268 and details["timeline"][2]["elapsed_seconds"] is None
    assert details["last_verified_sighting"]["id"] == second
    assert [(row["longitude"], row["latitude"]) for row in details["timeline"]] == [
        (78.07, 10.95), (78.11, 10.96), (None, None),
    ]
    timeline = page.get_by_role("region", name="Confirmed camera sightings")
    expect(timeline.get_by_text("4 min 28 sec")).to_be_visible()
    expect(timeline.get_by_text("Recording time unavailable")).to_be_visible()
    expect(timeline.get_by_text("Camera location not mapped")).to_be_visible()
    expect(page.get_by_text("Last verified camera sighting", exact=True).locator("..")).to_contain_text("East Gate")

    page.get_by_role("button", name="Plate search", exact=True).click()
    page.get_by_label("Plate", exact=True).fill("tEsT - 204")
    page.get_by_role("button", name="Search", exact=True).click()
    results = page.get_by_role("region", name="Plate search results")
    expect(results.get_by_role("button")).to_have_count(4, timeout=20000)
    expect(results.get_by_text("Dismissed", exact=True)).to_be_visible()
    results.get_by_role("button", name=f"Sighting #{second} ", exact=False).click()
    expect(page.get_by_role("img", name="Vehicle evidence")).to_be_visible(timeout=20000)
    return case_id, details, pending[dismissed]["id"], second, north, first


def main():
    if "--server" in sys.argv:
        run_server()
        return
    backend = [sys.executable, str(Path(__file__).resolve()), "--server"]
    frontend = ["node", "node_modules/vite/bin/vite.js", "--host", "127.0.0.1", "--port", "5174", "--strictPort"]
    with TemporaryDirectory(prefix="traxis-m3-") as evidence, database(evidence) as env:
        with httpx.Client(base_url=API + "/api/", timeout=15) as client:
            with server(backend, ROOT, env, API + "/api/health"), server(frontend, ROOT / "frontend", env, UI):
                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch(**browser_options(), headless=True)
                    page = browser.new_page(timezone_id="Asia/Kolkata")
                    page.route("https://tiles.openfreemap.org/**", lambda route: route.abort())
                    case_id, details, dismissed, sighting, north, first = test_workflow(page, client)
                    browser.close()
            with server(backend, ROOT, env, API + "/api/health"):
                assert get(client, f"cases/{case_id}", "case") == details
                history = get(client, "incidents?status=dismissed", "view")["items"]
                assert history[0]["id"] == dismissed and history[0]["reviewer"] == "Fixture operator"
                assert history[0]["decision_reason"] == "Dismissed fixture" and history[0]["reviewed_at"]
                assert client.get(f"sightings/{sighting}/evidence/plate", headers=auth("view")).content == jpeg()
                assert ingest(client, north, 1, " tESt -204 ", 8000) == (200, first)
                assert not get(client, "incidents", "view")["items"]
    print("Milestone 3 browser, API, migration, and restart checks passed with isolated fixtures.")


if __name__ == "__main__":
    main()
