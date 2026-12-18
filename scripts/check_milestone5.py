"""Rehearse Milestone 5 through the browser, API, disposable PostgreSQL and mock email."""

from datetime import datetime, timezone
import os
import sys
from tempfile import TemporaryDirectory
from time import monotonic
from zoneinfo import ZoneInfo

import httpx
from playwright.sync_api import expect, sync_playwright
from sqlalchemy import create_engine, make_url

from check_milestone3 import browser_options, API, ROOT, UI, auth, database, get, ingest, post, select_case, server, unlock_cases
from check_milestone4 import MockEmail, Resend, process_ready


START = "2026-02-10T04:30:00+00:00"
END = "2026-02-10T06:30:00+00:00"
RECORDING = "2026-02-10T04:44:00+00:00"


def traffic(client, mode, start=START, end=END):
    response = client.get("traffic", params={"mode": mode, "start": start, "end": end}, headers=auth("view"))
    response.raise_for_status()
    return response.json()


def configure(client, page):
    cameras = []
    for index, name in enumerate(("North Gate", "Middle Gate", "East Gate", "Remote Gate")):
        place = post(client, "locations", "admin", {
            "name": f"Original {name}", "latitude": 10.95 + .01 * index, "longitude": 78.07 + .01 * index,
        })
        cameras.append(post(client, "cameras", "admin", {
            "name": name, "location_id": place["id"], "source_type": "mjpeg" if index == 3 else "replay",
            "source_ref": "PHONE" if index == 3 else "fixture.mp4",
            "recording_started_at": None if index == 3 else RECORDING,
        }))
    north, middle, east, remote = cameras
    settings = page.get_by_role("button", name="Settings", exact=True)
    settings.click()
    page.get_by_label("Administrator access token").fill("fixture-admin")
    page.get_by_role("button", name="Unlock", exact=True).click()
    connections = page.get_by_role("region", name="Camera connections")
    for source, target in ((north, middle), (middle, east)):
        connections.get_by_label("From camera").select_option(str(source["id"]))
        connections.get_by_label("To camera").select_option(str(target["id"]))
        connections.get_by_role("button", name="Add connection").click()
        expect(connections.get_by_text(f'{source["name"]} (#{source["id"]}) → {target["name"]} (#{target["id"]})',
                                       exact=True)).to_be_visible()
    post(client, f"cameras/{remote['id']}/mode", "admin", {"mode": "running"})
    assert client.get("camera-links", headers=auth("view")).status_code == 401
    assert client.post("camera-links", headers=auth("admin"), json={
        "from_camera_id": north["id"], "to_camera_id": north["id"],
    }).status_code == 422
    return cameras


def check_camera_edit(page, client, camera, earlier_id):
    camera_id = camera["id"]
    path = f"cameras/{camera_id}/details"
    historical = get(client, f"sightings/{earlier_id}", "view")
    config = next(row for row in get(client, "agent/cameras", "ingest") if row["id"] == camera_id)
    data = {"name": "Renamed Live Camera", "location_id": config["location_id"]}
    assert client.post(path, headers=auth("view"), json=data).status_code == 401
    assert client.post(path, headers=auth("admin"), json={**data, "name": "   "}).status_code == 422
    assert client.post(path, headers=auth("admin"), json={**data, "location_id": 9223372036854775807}).status_code == 404

    page.get_by_role("button", name="Settings", exact=True).click()
    page.get_by_label("Location name", exact=True).fill("New Campus Entrance")
    page.get_by_label("Latitude", exact=True).fill("11.25")
    page.get_by_label("Longitude", exact=True).fill("78.5")
    page.get_by_role("button", name="Add location", exact=True).click()
    card = page.locator(".camera-control").filter(has=page.get_by_role("region", name=camera["name"], exact=True))
    card.get_by_text("Edit camera", exact=True).click()
    edit = card.get_by_role("form", name="Camera details")
    expect(edit.get_by_label("Camera name")).to_have_value(camera["name"])
    expect(edit.get_by_label("Location")).to_have_value(str(config["location_id"]))
    edit.get_by_label("Camera name").fill(data["name"])
    edit.get_by_label("Location").select_option(label="New Campus Entrance")
    edit.get_by_role("button", name="Save camera details").click()
    updated = page.get_by_role("region", name=data["name"], exact=True)
    expect(updated.get_by_text(f"New Campus Entrance · Camera #{camera_id}")).to_be_visible()

    after = next(row for row in get(client, "agent/cameras", "ingest") if row["id"] == camera_id)
    assert after["location"] == "New Campus Entrance" and after["location_id"] != config["location_id"]
    for field in ("mode", "revision", "sample_hz", "source_type", "source_ref"):
        assert after[field] == config[field], field
    assert get(client, f"sightings/{earlier_id}", "view") == historical
    _, fresh_id = ingest(client, after, 507, "UNLISTED507", 1_000, captured_at="2026-02-10T05:15:00Z")
    fresh = get(client, f"sightings/{fresh_id}", "view")
    assert (fresh["camera"], fresh["location"], fresh["latitude"], fresh["longitude"]) == (
        data["name"], "New Campus Entrance", 11.25, 78.5,
    )

    page.get_by_role("button", name="Operations", exact=True).click()
    page.get_by_label("Locations").select_option(label="New Campus Entrance")
    expect(updated.get_by_text(f"New Campus Entrance · Camera #{camera_id}")).to_be_visible()
    expect(page.get_by_role("region", name="North Gate", exact=True)).to_have_count(0)


def exercise(page, client, engine, provider, mock):
    page.goto(UI)
    page.wait_for_load_state("networkidle")
    page.get_by_label("Evidence access token").fill("fixture-view")
    page.get_by_role("button", name="Unlock evidence").click()
    north, middle, east, remote = configure(client, page)
    case_id = post(client, "cases", "case", {
        "plate": "M5 FICTION 21", "vehicle_description": "Fictional demonstration car",
        "reported_at": START, "last_known_location": "Reported fixture library",
        "owner_contact": "Fictional phone contact", "contact_verified": True,
    })["id"]
    owner = "panel-team@example.com"
    post(client, f"cases/{case_id}/owner-email", "case", {"email": owner})
    post(client, f"cases/{case_id}/owner-email/verify", "case", {"email": owner, "verified": True})

    page.get_by_role("button", name="Operations", exact=True).click()
    panel = page.get_by_role("complementary", name="Incidents")
    expect(panel.get_by_text("No incidents awaiting review.")).to_be_visible()
    for camera in (north, middle, east, remote):
        expect(page.get_by_role("region", name=camera["name"], exact=True)).to_be_visible()
    status, first = ingest(client, north, 500, "M5 - FICTION 21", 8_000)
    assert status == 201 and ingest(client, north, 500, "M5 - FICTION 21", 8_000) == (200, first)
    _, second = ingest(client, east, 501, "M5FICTION21", 276_000)
    assert not mock.calls
    expect(panel.get_by_role("status").get_by_text("2 awaiting review")).to_be_visible()
    incidents = {row["sighting"]["id"]: row for row in get(client, "incidents", "view")["items"]}
    assert set(incidents) == {first, second}
    alert = page.get_by_role("region", name="New watchlist alert")
    expect(alert.get_by_text("New watchlist match")).to_be_visible()
    assert alert.evaluate("node => Math.abs(innerHeight - node.getBoundingClientRect().bottom - 16) < 1"), (
        "The alert must stay anchored to the viewport above the glass cards."
    )
    alert.get_by_role("button", name="Review alert").click()
    expect(panel.get_by_role("img", name="Vehicle evidence")).to_be_visible()
    expect(panel.get_by_role("img", name="License plate crop")).to_be_visible()
    incident_map = panel.get_by_role("figure", name="Selected incident location")
    expect(incident_map.get_by_role("button", name="Sighting 1: East Gate")).to_have_attribute("aria-pressed", "true")
    page.get_by_label("Review access token").fill("fixture-review")
    panel.get_by_role("button", name="Unlock", exact=True).click()
    panel.get_by_label("Decision reason").fill("Fixture evidence checked")
    panel.get_by_role("button", name="Confirm sighting and notify owner").click()
    expect(panel.get_by_text("Owner notification requested.", exact=False)).to_be_visible()
    post(client, f"incidents/{incidents[first]['id']}/decision", "review", {
        "status": "confirmed", "reason": "Earlier fixture checked",
    })
    process_ready(engine, provider)
    assert len(mock.calls) == 1 and mock.calls[0][1] == owner
    panel.get_by_label("Incident status").select_option("confirmed")
    expect(panel.get_by_role("button", name="M5FICTION21 East Gate", exact=False)).to_be_visible()

    timed = traffic(client, "replay")
    assert timed["totals"] == {"passages": 2, "distinct_readable": 1, "unreadable": 0, "uncertain": 0}
    assert [row["passages"] for row in timed["hourly"]] == [2, 0, 0]
    assert [(row["name"], row["passages"]) for row in timed["cameras"]] == [
        ("East Gate", 1), ("Middle Gate", 0), ("North Gate", 1),
    ]
    assert traffic(client, "live")["totals"]["passages"] == 0
    assert traffic(client, "all", "2026-02-10T04:44:00Z", "2026-02-10T04:44:08Z")["totals"]["passages"] == 0
    page.get_by_role("button", name="Traffic", exact=True).click()
    page.get_by_label("From", exact=True).fill("2026-02-10T10:00")
    page.get_by_label("To", exact=True).fill("2026-02-10T12:00")
    page.get_by_label("Source", exact=True).select_option("replay")
    page.get_by_role("button", name="Apply filters").click()
    expect(page.get_by_role("region", name="Passages per camera").get_by_text("North Gate")).to_be_visible()
    expect(page.get_by_text("Downtime · waiting for laptop", exact=True)).to_be_visible()
    page.get_by_label("Source", exact=True).select_option("live")
    page.get_by_role("button", name="Apply filters").click()
    expect(page.get_by_text("No passages in the selected window.")).to_be_visible()

    page.get_by_role("button", name="Settings", exact=True).click()
    expect(page.get_by_label("Administrator access token")).to_have_count(0)
    rename = page.get_by_role("region", name="Rename a location")
    rename.get_by_label("Location", exact=True).select_option(str(north["location_id"]))
    rename.get_by_label("New location name").fill("Renamed campus gate")
    rename.get_by_role("button", name="Rename location").click()
    expect(rename.get_by_role("option", name="Renamed campus gate")).to_have_count(1)
    assert get(client, f"sightings/{first}", "view")["location"] == "Original North Gate"

    _, unknown = ingest(client, remote, 502, "M5FICTION21", 1_000, captured_at="2026-02-10T05:03:00+00:00")
    remote_incident, = get(client, "incidents", "view")["items"]
    post(client, f"incidents/{remote_incident['id']}/decision", "review", {
        "status": "confirmed", "reason": "Fixture in incomplete network",
    })
    ingest(client, remote, 503, None, 1_000, captured_at="2026-02-10T05:04:00+00:00", read_status="unreadable")
    _, uncertain = ingest(client, remote, 504, "M5FICTION21", 1_000,
                          captured_at="2026-02-10T05:05:00+00:00", read_status="uncertain")
    assert traffic(client, "all")["totals"] == {
        "passages": 5, "distinct_readable": 1, "unreadable": 1, "uncertain": 1,
    }
    uncertain_incident, = get(client, "incidents", "view")["items"]
    assert uncertain_incident["sighting"]["id"] == uncertain and len(mock.calls) == 1
    post(client, f"incidents/{uncertain_incident['id']}/decision", "review", {
        "status": "dismissed", "reason": "Uncertain read fixture",
    })
    details = get(client, f"cases/{case_id}", "case")
    assert [row["id"] for row in details["timeline"]] == [first, second, unknown]
    assert [row.get("network_status") for row in details["timeline"]] == [None, "compatible", "coverage_unknown"]
    assert details["notifications"][0]["attempts"][0]["status"] == "submitted"

    unlock_cases(page)
    select_case(page, case_id)
    timeline = page.get_by_role("region", name="Confirmed camera sightings")
    expect(timeline.get_by_text("4 min 28 sec")).to_be_visible()
    expect(timeline.get_by_text("Compatible with the configured network")).to_be_visible()
    expect(timeline.get_by_text("Connection unknown with current coverage")).to_be_visible()
    pin = timeline.get_by_role("button", name="Sighting 2: East Gate", exact=True)
    pin.click(timeout=20_000)
    expect(pin).to_have_attribute("aria-pressed", "true")
    evidence = timeline.get_by_role("region", name="Selected sighting evidence")
    expect(evidence.get_by_role("heading", name=f"Sighting #{second}", exact=False)).to_be_visible()
    expect(evidence.get_by_role("img", name="Vehicle evidence")).to_be_visible()
    expect(page.get_by_role("region", name="Notification history").get_by_text(f"Sighting #{second} · Submitted")).to_be_visible()

    page.get_by_role("button", name="Watchlist", exact=True).click()
    expect(page.get_by_role("region", name="Watchlist entries")).to_be_visible()
    expect(page.get_by_label("Review access token")).to_have_count(0)

    page.get_by_role("button", name="Operations", exact=True).click()
    expect(panel.get_by_text("No incidents awaiting review.")).to_be_visible()
    panel.get_by_label("Incident status").select_option("confirmed")
    expect(panel.get_by_role("button", name="M5FICTION21 East Gate", exact=False)).to_be_visible()
    flag = post(client, "watchlist", "review", {
        "plate": "REVIEW50", "reason": "Independent fixture flag", "active_from": START, "active_until": END,
    })
    _, flagged_sighting = ingest(client, remote, 505, "REVIEW50", 2_000, captured_at="2026-02-10T05:10:00Z")
    assert ingest(client, remote, 505, "REVIEW50", 2_000, captured_at="2026-02-10T05:10:00Z") == (200, flagged_sighting)
    expect(alert.get_by_text("REVIEW50 · Remote Gate")).to_be_visible()
    alert.get_by_role("button", name="Review alert").click()
    expect(panel.get_by_text("Independent fixture flag")).to_be_visible()
    expect(incident_map.get_by_role("button", name="Sighting 1: Remote Gate")).to_have_attribute("aria-pressed", "true")
    expect(panel.get_by_label("Review access token")).to_have_count(0)
    expect(panel.get_by_role("button", name="Confirm sighting and notify owner")).to_have_count(0)
    panel.get_by_label("Decision reason").fill("Flagged fixture reviewed")
    panel.get_by_role("button", name="Confirm match").click()
    expect(panel.get_by_text("Flagged fixture reviewed")).to_be_visible()
    post(client, f"watchlist/{flag['id']}/retire", "review", {})
    assert not get(client, "incidents", "view")["items"] and len(mock.calls) == 1

    page.get_by_role("button", name="Cases", exact=True).click()
    expect(page.get_by_label("Case staff access token")).to_have_count(0)
    select_case(page, case_id)
    check_camera_edit(page, client, remote, unknown)
    return case_id, details, middle


def main():
    backend = [sys.executable, str(ROOT / "scripts/check_milestone3.py"), "--server"]
    frontend = ["node", "node_modules/vite/bin/vite.js", "--host", "127.0.0.1", "--port", "5174", "--strictPort"]
    mock = MockEmail()
    with TemporaryDirectory(prefix="traxis-m5-") as evidence, database(evidence) as env:
        engine = create_engine(make_url(env["DATABASE_URL"]).set(drivername="postgresql+psycopg"), hide_parameters=True)
        provider = Resend("fixture-provider", "TRAXIS <demo@example.com>", "desk@example.com",
                          ZoneInfo("Asia/Kolkata"), transport=httpx.MockTransport(mock.request))
        with httpx.Client(base_url=API + "/api/", timeout=15) as client:
            with server(backend, ROOT, env, API + "/api/health"), server(frontend, ROOT / "frontend", env, UI):
                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch(**browser_options(), headless=True)
                    page = browser.new_page(timezone_id="Asia/Kolkata")
                    page.route("https://tiles.openfreemap.org/**", lambda route: route.abort())
                    started = monotonic()
                    case_id, details, middle = exercise(page, client, engine, provider, mock)
                    print(f"Browser/API rehearsal completed in {monotonic() - started:.1f} s.", flush=True)
                    if screenshot := os.getenv("TRAXIS_M5_SCREENSHOT"):
                        page.screenshot(path=screenshot, full_page=True)
                    page.get_by_role("button", name="Watchlist", exact=True).click()
                    page.get_by_role("button", name="Lock review access").click()
                    page.get_by_label("Review access token").fill("fixture-view")
                    page.get_by_role("button", name="Unlock", exact=True).click()
                    expect(page.get_by_role("alert")).to_contain_text("Enter a valid access token")
                    page.get_by_label("Review access token").fill("fixture-review")
                    page.get_by_role("button", name="Unlock", exact=True).click()
                    expect(page.get_by_role("region", name="Watchlist entries")).to_be_visible()
                    page.get_by_role("button", name="Lock workspace").click()
                    expect(page.get_by_role("navigation", name="Workspace")).to_have_count(0)
                    page.get_by_label("Evidence access token").fill("fixture-view")
                    page.get_by_role("button", name="Unlock evidence").click()
                    for tab, label in (("Settings", "Administrator access token"), ("Cases", "Case staff access token"),
                                       ("Watchlist", "Review access token")):
                        page.get_by_role("button", name=tab, exact=True).click()
                        expect(page.get_by_label(label)).to_be_visible()
                    browser.close()
            with server(backend, ROOT, env, API + "/api/health"):
                assert get(client, f"cases/{case_id}", "case") == details
                links = get(client, "camera-links", "admin")
                assert len(links) == 2
                assert client.delete(f"camera-links/{middle['id']}/{links[1]['to_camera_id']}",
                                     headers=auth("admin")).status_code == 204
                after = get(client, f"cases/{case_id}", "case")
                assert after["timeline"][1]["network_status"] == "coverage_unknown"
                assert [row["id"] for row in after["timeline"]] == [row["id"] for row in details["timeline"]]
        provider.client.close()
        engine.dispose()
    print("Milestone 5 isolated traffic, four camera configs, watchlist, map and restart checks passed.")


if __name__ == "__main__":
    main()
