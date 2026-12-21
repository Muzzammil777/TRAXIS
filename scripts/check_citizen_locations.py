"""Exercise the public intake, private case review, and location picker."""

import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

import httpx
from playwright.sync_api import expect, sync_playwright

from check_milestone3 import browser_options, API, ROOT, UI, auth, database, get, ingest, post, server, unlock_cases


REPORT = {
    "plate": "FICT REPORT 42",
    "vehicle_description": "Silver hatchback",
    "last_seen_at": "2026-02-10T10:30:00Z",
    "last_known_location": "Park entrance",
    "owner_contact": "fixture-owner@example.test",
}
STYLE = {"version": 8, "sources": {}, "layers": [{"id": "background", "type": "background",
                                                "paint": {"background-color": "#223340"}}]}


def check_reports(page, client):
    page.goto(UI)
    page.get_by_role("link", name="Report a missing vehicle").click()
    page.get_by_label("Registration plate").fill(REPORT["plate"])
    page.get_by_label("Vehicle description").fill(REPORT["vehicle_description"])
    page.get_by_label("Last seen time").fill("2026-02-10T10:30")
    page.get_by_label("Last known location").fill(REPORT["last_known_location"])
    page.get_by_label("Phone or email").fill(REPORT["owner_contact"])
    page.get_by_role("button", name="Submit report", exact=True).click()
    expect(page.get_by_role("heading", name="Report received")).to_be_visible()
    receipt = page.locator(".report-reference").inner_text()
    replay = client.post("citizen-reports", json=dict(REPORT, receipt=receipt))
    assert replay.status_code == 201 and replay.json() == {"receipt": receipt}

    assert client.get("citizen-reports").status_code == 401
    assert client.get("citizen-reports", headers=auth("view")).status_code == 401
    assert client.get("citizen-reports", headers=auth("admin")).status_code == 401
    report, = get(client, "citizen-reports", "case")["items"]
    assert report["receipt"] == receipt and report["owner_contact"] == REPORT["owner_contact"]
    assert all(row["plate"] != REPORT["plate"] for row in get(client, "cases", "case")["items"])
    assert all(row["plate"] != REPORT["plate"] for row in get(client, "watchlist", "review")["items"])
    approve = f"citizen-reports/{report['id']}/open-case"
    assert client.post(approve, json={"contact_verified": True}).status_code == 401
    assert client.post(approve, headers=auth("case"), json={"contact_verified": False}).status_code == 422

    page.get_by_role("link", name="Staff dashboard").click()
    page.get_by_label("Evidence access token").fill("fixture-view")
    page.get_by_role("button", name="Unlock evidence").click()
    unlock_cases(page)
    page.get_by_text("Citizen reports", exact=True).click()
    page.get_by_text(REPORT["plate"], exact=True).click()
    expect(page.get_by_text(REPORT["owner_contact"], exact=True)).to_be_visible()
    page.get_by_label("I verified the owner contact.").first.check()
    intake = page.locator(".citizen-report-review")
    intake.get_by_label("Search from", exact=True).fill("2026-02-10T10:00")
    intake.get_by_label("Search until", exact=True).fill("2026-02-10T11:00")
    page.get_by_role("button", name="Open case from report").click()
    expect(page.get_by_text("No reports awaiting review.")).to_be_visible()
    case_id = post(client, approve, "case", {"contact_verified": True})["case_id"]
    expect(page.get_by_role("heading", name=f"Case #{case_id}", exact=True)).to_be_visible()
    details = get(client, f"cases/{case_id}", "case")
    assert details["last_known_at"] == "2026-02-10T10:30:00+00:00"
    assert details["reported_at"] == report["submitted_at"] and not details["notifications"]
    assert sum(row["case_id"] == case_id for row in get(client, "watchlist", "review")["items"]) == 1
    assert get(client, "citizen-reports", "case")["items"] == []

    response = client.post("citizen-reports", json=dict(REPORT, receipt=str(uuid4())))
    assert response.status_code == 201
    pending, = get(client, "citizen-reports", "case")["items"]
    post(client, f"citizen-reports/{pending['id']}/dismiss", "case", {"reason": "Duplicate report"})
    assert get(client, "citizen-reports", "case")["items"] == []
    assert client.post(f"citizen-reports/{pending['id']}/open-case", headers=auth("case"),
                       json={"contact_verified": True}).status_code == 409


def check_locations(page, client):
    page.route("https://nominatim.openstreetmap.org/search?*", lambda route: route.fulfill(json=[
        {"display_name": "Karur, Tamil Nadu, India", "lat": "10.960100", "lon": "78.076600"},
    ]))
    page.route("https://tiles.openfreemap.org/**", lambda route: route.fulfill(json=STYLE))
    original = post(client, "locations", "admin", {"name": "Original gate"})
    camera = post(client, "cameras", "admin", {"name": "Fixture live camera", "location_id": original["id"],
                                             "source_type": "mjpeg", "source_ref": "PHONE"})
    page.get_by_role("button", name="Settings", exact=True).click()
    page.get_by_label("Administrator access token").fill("fixture-admin")
    page.get_by_role("button", name="Unlock", exact=True).click()
    page.get_by_role("button", name="Find location on map").click()
    picker = page.get_by_role("region", name="Location search and map")
    picker.get_by_label("Search for a place").fill("Karur")
    picker.get_by_label("Search for a place").press("Enter")
    picker.get_by_role("button", name="Karur, Tamil Nadu, India").click()
    name = page.get_by_label("Location name", exact=True)
    latitude = page.get_by_label("Latitude", exact=True)
    longitude = page.get_by_label("Longitude", exact=True)
    expect(name).to_have_value("Karur, Tamil Nadu, India")
    expect(latitude).to_have_value("10.960100")
    expect(longitude).to_have_value("78.076600")
    expect(picker.get_by_role("img", name="Selected location")).to_be_visible()
    picker.locator("canvas").click(position={"x": 70, "y": 82})
    expect(latitude).not_to_have_value("10.960100")
    expect(longitude).not_to_have_value("78.076600")
    point = float(latitude.input_value()), float(longitude.input_value())
    page.get_by_role("button", name="Add location", exact=True).click()
    expect(name).to_have_value("")
    saved = next(row for row in get(client, "locations", "admin") if row["name"] == "Karur, Tamil Nadu, India")
    card = page.locator(".camera-control").filter(has=page.get_by_role("region", name=camera["name"], exact=True))
    card.get_by_text("Edit camera", exact=True).click()
    edit = card.get_by_role("form", name="Camera details")
    edit.get_by_label("Location").select_option(str(saved["id"]))
    edit.get_by_role("button", name="Save camera details").click()
    expect(card.get_by_text(f"Karur, Tamil Nadu, India · Camera #{camera['id']}")).to_be_visible()
    _, sighting_id = ingest(client, camera, 701, "MAPTEST", 1000, captured_at="2026-02-10T11:00:00Z")
    sighting = get(client, f"sightings/{sighting_id}", "view")
    assert (sighting["latitude"], sighting["longitude"]) == point


def main():
    api = [sys.executable, str(ROOT / "scripts/check_milestone3.py"), "--server"]
    ui = ["node", "node_modules/vite/bin/vite.js", "--host", "127.0.0.1", "--port", "5174", "--strictPort"]
    with TemporaryDirectory(prefix="traxis-citizen-") as evidence, database(evidence) as env:
        with server(api, ROOT, env, API + "/api/health"), server(ui, ROOT / "frontend", env, UI):
            with httpx.Client(base_url=API + "/api/", timeout=15) as client, sync_playwright() as playwright:
                browser = playwright.chromium.launch(**browser_options(), headless=True, args=["--enable-unsafe-swiftshader"])
                page = browser.new_page(timezone_id="UTC")
                assert client.get("ready").json()["status"] == "ready"
                check_reports(page, client)
                check_locations(page, client)
                browser.close()
    print("Citizen submission, restricted review, case conversion, and location map checks passed.")


if __name__ == "__main__":
    main()
