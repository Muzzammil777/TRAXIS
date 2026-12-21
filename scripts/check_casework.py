"""Verify incident assignment, case bookmarks and staff handover."""
import sys
from tempfile import TemporaryDirectory

import httpx
from playwright.sync_api import expect, sync_playwright
import psycopg

from check_milestone3 import ROOT, auth, browser_options, database, get, ingest, post, server, unlock_cases, select_case
from check_staff_governance import MEMBERS

API = "http://127.0.0.1:8006"
UI = "http://127.0.0.1:5176"


def exercise(client, db):
    reviewer, name, roles = MEMBERS["review@example.com"]
    db.execute("INSERT INTO traxis.staff_members(user_id,display_name,roles) VALUES (%s,%s,%s)", (reviewer, name, roles))
    site = post(client, "locations", "admin", {"name": "Casework fixture"})
    camera = post(client, "cameras", "admin", {
        "name": "Diary camera", "source_type": "mjpeg", "source_ref": "PHONE", "location_id": site["id"],
    })
    case_id = post(client, "cases", "case", {
        "plate": "FIXTURETEAM", "vehicle_description": "Fictional car", "reported_at": "2026-02-11T09:00:00Z",
        "last_known_location": "Fixture site", "owner_contact": "fixture@example.test", "contact_verified": True,
    })["id"]
    _, sighting = ingest(client, camera, 951, "FIXTURETEAM", 0, captured_at="2026-02-11T09:04:00Z")
    incident = get(client, "incidents", "view")["items"][0]["id"]
    assignment = f"incidents/{incident}/assignment"
    assert client.post(assignment, headers=auth("view"), json={"user_id": str(reviewer)}).status_code == 401
    post(client, assignment, "review", {"user_id": str(reviewer)})
    post(client, assignment, "review", {"user_id": str(reviewer)})
    assert get(client, assignment, "review")["name"] == name
    notes = f"cases/{case_id}/notes"
    assert client.post(notes, headers=auth("case"), json={"note": "Wrong case evidence", "sighting_id": 1}).status_code == 422
    post(client, notes, "case", {"note": "Check the fictional bumper.", "sighting_id": sighting})
    db.execute("UPDATE traxis.sightings SET created_at=now()-interval '40 minutes' WHERE id=%s", (sighting,))
    check = get(client, "shift-handover", "case")["cases"][0]
    assert check["case_id"] == case_id and check["overdue"] == 1
    post(client, "shift-handover", "case", {"note": "Incoming shift can review the fixture."})
    assert client.get("shift-handover", headers=auth("view")).status_code == 401
    post(client, f"incidents/{incident}/decision", "review", {"status": "confirmed", "reason": "Fixture verified."})
    events = get(client, f"cases/{case_id}/activity", "case")
    assert {row["kind"] for row in events} == {"note", "assignment", "decision", "report", "observation"}
    assert sum(row["kind"] == "assignment" for row in events) == 1
    assert all("example.test" not in str(row) for row in events)
    return case_id


def test_ui(page, case_id):
    page.goto(UI)
    page.get_by_label("Evidence access token").fill("fixture-view")
    page.get_by_role("button", name="Unlock evidence").click()
    unlock_cases(page)
    page.get_by_text("Shift handover", exact=True).click()
    expect(page.get_by_text("Incoming shift can review the fixture.", exact=True)).to_be_visible()
    page.get_by_label("Handover note", exact=True).fill("End of fictional shift.")
    page.get_by_role("button", name="Save handover").click()
    expect(page.get_by_text("End of fictional shift.", exact=True)).to_be_visible()
    select_case(page, case_id)
    page.get_by_text("Case diary and evidence bookmarks", exact=True).click()
    expect(page.get_by_text("Check the fictional bumper.", exact=True)).to_be_visible()
    page.get_by_label("Case note", exact=True).fill("Fictional follow-up recorded.")
    page.get_by_role("button", name="Save case note").click()
    expect(page.get_by_text("Fictional follow-up recorded.", exact=True)).to_be_visible()


def main():
    backend = [sys.executable, str(ROOT / "scripts/check_milestone3.py"), "--server"]
    frontend = ["node", "node_modules/vite/bin/vite.js", "--host", "127.0.0.1", "--port", "5176", "--strictPort"]
    with TemporaryDirectory(prefix="traxis-casework-") as evidence, database(evidence) as env:
        env.update(VITE_API_URL=API, TRAXIS_FRONTEND_ORIGIN=UI, TRAXIS_TEST_API_PORT="8006")
        with server(backend, ROOT, env, API + "/api/health"), server(frontend, ROOT / "frontend", env, UI):
            with httpx.Client(base_url=API + "/api/", timeout=15) as client, sync_playwright() as playwright:
                with psycopg.connect(env["DATABASE_URL"], autocommit=True) as db:
                    case_id = exercise(client, db)
                browser = playwright.chromium.launch(**browser_options(), headless=True)
                page = browser.new_page()
                page.route("**/*", lambda route: route.continue_() if route.request.url.startswith((UI + "/", API + "/"))
                           else route.abort())
                test_ui(page, case_id)
                browser.close()
    print("Protected assignment, chronological case diary, evidence bookmarks and shift handover passed.")


if __name__ == "__main__":
    main()
