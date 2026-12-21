"""Check non-mutating OCR lookalikes and case timestamp advisories."""
import sys
from tempfile import TemporaryDirectory

import httpx
from playwright.sync_api import expect, sync_playwright

from check_milestone3 import ROOT, auth, browser_options, database, get, ingest, post, select_case, server, unlock_cases

API = "http://127.0.0.1:8014"
UI = "http://127.0.0.1:5184"


def exercise(client, page):
    cameras = []
    for name, latitude in [("Fixture North", 11.0), ("Fixture South", 10.98)]:
        site = post(client, "locations", "admin", {"name": name, "latitude": latitude, "longitude": 77.0})
        cameras.append(post(client, "cameras", "admin", {
            "name": name, "source_type": "mjpeg", "source_ref": "PHONE", "location_id": site["id"],
        }))
    fixture = "FIXTUREO2"
    window = {"start": "2026-02-11T09:00:00Z", "end": "2026-02-11T10:00:00Z"}
    _, first = ingest(client, cameras[0], 601, fixture, 0, captured_at="2026-02-11T09:04:00Z")
    _, last = ingest(client, cameras[1], 602, fixture, 0, captured_at="2026-02-11T09:04:01Z")
    _, alternate = ingest(client, cameras[0], 603, "FIXTURE02", 0, captured_at="2026-02-11T09:04:02Z")
    ingest(client, cameras[0], 604, "FIXTURE02", 0, captured_at=window["end"])
    ingest(client, cameras[1], 605, "FIXTURE02", 0, captured_at="2026-02-11T09:04:03Z")
    case_id = post(client, "cases", "case", {
        "plate": fixture, "vehicle_description": "Fictional hatchback", "reported_at": window["end"],
        "last_known_location": "Fixture site", "owner_contact": "fixture@example.test", "contact_verified": True,
        "investigation": window,
    })["id"]
    root = f"investigations/{case_id}"
    scoped = post(client, root, "case", {**window, "camera_id": cameras[0]["id"]})["id"]
    assert client.get(f"{root}/{scoped}/lookalikes", headers=auth("view")).status_code == 401
    lookalikes = get(client, f"{root}/{scoped}/lookalikes", "case")
    assert [row["id"] for row in lookalikes["items"]] == [alternate]
    cases = get(client, root, "case")["items"]
    initial = next(row["id"] for row in cases if row["camera_id"] is None)
    matches = get(client, f"{root}/{initial}", "case")["items"]
    assert [row["sighting_id"] for row in matches] == [first, last]
    for match in reversed(matches):
        post(client, f"incidents/{match['incident_id']}/decision", "review", {
            "status": "confirmed", "reason": "Separate fictional confirmation.",
        })
    state = get(client, f"cases/{case_id}", "case")
    assert [row["id"] for row in state["timeline"]] == [first, last]
    assert state["timeline"][1]["capture_consistency"] == {
        "kind": "simultaneous_read", "compared_sighting_id": first,
    }
    assert alternate not in [row["sighting_id"] for row in get(client, "incidents", "view")["items"]]
    assert not state["notifications"]
    page.goto(UI)
    page.get_by_label("Evidence access token").fill("fixture-view")
    page.get_by_role("button", name="Unlock evidence").click()
    unlock_cases(page)
    select_case(page, case_id)
    expect(page.get_by_text("Check camera clocks and plate evidence.", exact=False)).to_be_visible()
    page.get_by_text("Historical investigation", exact=True).click()
    page.get_by_text("Check lookalike plate reads", exact=True).click()
    expect(page.get_by_text("FIXTURE02", exact=True)).to_be_visible()
    expect(page.get_by_role("button", name=f"Inspect lookalike #{alternate}")).to_be_visible()


def main():
    backend = [sys.executable, str(ROOT / "scripts/check_milestone3.py"), "--server"]
    frontend = ["node", "node_modules/vite/bin/vite.js", "--host", "127.0.0.1", "--port", "5184", "--strictPort"]
    with TemporaryDirectory(prefix="traxis-advisory-") as evidence, database(evidence) as env:
        env.update(VITE_API_URL=API, TRAXIS_FRONTEND_ORIGIN=UI, TRAXIS_TEST_API_PORT="8014")
        with server(backend, ROOT, env, API + "/api/health"), server(frontend, ROOT / "frontend", env, UI):
            with httpx.Client(base_url=API + "/api/", timeout=15) as client, sync_playwright() as playwright:
                browser = playwright.chromium.launch(**browser_options(), headless=True)
                page = browser.new_page()
                page.route("**/*", lambda route: route.continue_() if route.request.url.startswith((UI + "/", API + "/"))
                           else route.abort())
                exercise(client, page)
                browser.close()
    print("Scoped OCR alternatives, timestamp advisory, independent confirmations and absence of notifications passed.")


if __name__ == "__main__":
    main()
