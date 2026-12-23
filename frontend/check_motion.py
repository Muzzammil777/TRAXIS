"""Browser smoke test for the local production preview. All API replies are synthetic."""
from pathlib import Path
from urllib.parse import urlsplit
import os
import shutil

from playwright.sync_api import sync_playwright, expect

SITE = os.environ.get("TRAXIS_TEST_UI", "http://127.0.0.1:4189")
if urlsplit(SITE).hostname != "127.0.0.1":
    raise ValueError("Use a local preview.")
OUTPUT = os.environ.get("TRAXIS_SCREENSHOTS")
EMPTY = {"items": [], "next_before": None}
CAMERA = dict(id=1, name="West gate", location="Test campus", location_id=1,
              source_type="replay", status="running", sample_hz=1, sequence=1, has_image=True)
ROW = dict(id=1, camera="West gate", normalized_plate="DEMO1", read_status="readable",
           timestamp_ms=3000, frame_count=2, vehicle_confidence=None,
           ocr_confidence=None, plate_confidence=None)
CASE = dict(id=1, plate="DEMO1", reported_at="2026-01-01T10:00:00Z",
            last_known_location="Test campus", closed_at=None, timeline=[], notifications=[])
COUNTS = dict(passages=4, distinct_readable=2, unreadable=1, uncertain=0)
REPORT = dict(totals=COUNTS, cameras=[dict(CAMERA, **COUNTS)], camera_health=[CAMERA],
              hourly=[dict(hour="2026-01-01T10:00:00Z", passages=4)])
IMAGE = '<svg xmlns="http://www.w3.org/2000/svg" width="480" height="240"><text x="150" y="125" fill="white">Synthetic test frame</text></svg>'


def check(browser, mobile):
    page = browser.new_page(viewport={"width": 390 if mobile else 1440, "height": 860},
                            reduced_motion="reduce" if mobile else "no-preference", service_workers="block")
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    held, failures = {}, set()
    data = {"worker-status": {"status": "connected", "last_seen_at": None, "queued_uploads": 2, "rejected_uploads": 0},
            "ready": {"build": "local", "status": "ready"}, "sightings": [ROW], "operations": [CAMERA], "operations/locations": [],
            "incidents": EMPTY, "traffic": REPORT, "traffic/sightings": dict(EMPTY, items=[ROW]),
            "cameras/1/preview": IMAGE, "sightings/1/evidence/vehicle": IMAGE,
            "cases": dict(EMPTY, items=[CASE]), "cases/1": CASE, "citizen-reports": EMPTY,
            "review/access": {"reviewer": "Fixture"}, "watchlist": EMPTY, "locations": [],
            "cameras": [], "camera-links": []}

    def reply(route, key):
        if key in failures:
            route.fulfill(status=503, json={"detail": "Fixture unavailable"})
        elif key not in data:
            errors.append(key)
            route.abort()
        elif data[key] == IMAGE:
            route.fulfill(content_type="image/svg+xml", body=IMAGE)
        else:
            route.fulfill(json=data[key])

    def intercept(route):
        url = route.request.url
        if url.startswith(SITE + "/"):
            return route.continue_()
        if not url.startswith("http://127.0.0.1:8000/api/"):
            errors.append(url)
            return route.abort()
        key = urlsplit(url).path[5:]
        if key in held:
            held[key].append(route)
        else:
            reply(route, key)

    def release(key, *, skeleton=True):
        if skeleton:
            expect(page.locator(".skeleton:visible").first).to_be_visible()
        for _ in range(100):
            if held[key]:
                break
            page.wait_for_timeout(20)
        assert held[key], key
        for route in held.pop(key):
            reply(route, key)

    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    def tab(name):
        button(name).click()
        expect(button(name)).to_have_attribute("aria-current", "page")
        expect(button(name)).to_be_in_viewport(ratio=0.99)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name

    def unlock():
        page.locator(".unlock input").fill("fixture")
        button("Unlock").click()

    page.route("**/*", intercept)
    page.goto(SITE)
    held.update(operations=[], incidents=[])
    page.locator("#token").fill("fixture")
    button("Unlock evidence").click()
    wall = page.locator(".skeleton-wall")
    expect(wall).to_be_visible()
    expect(wall.locator("i").first).to_have_css("animation-name", "none" if mobile else "scan")
    if OUTPUT and not mobile:
        page.screenshot(path=Path(OUTPUT) / "operations-loading.png")
    release("incidents")
    release("operations")
    expect(page.locator(".camera-preview img")).to_be_visible()
    expect(page.locator(".recent-camera .sighting")).to_be_visible()
    expect(page.get_by_text("No incidents awaiting review.")).to_be_visible()
    page.get_by_label("Incident status").select_option("confirmed")
    expect(page.get_by_text("No confirmed incidents.")).to_be_visible()
    if mobile:
        button("All pages").click()
        expect(button("All pages")).to_have_attribute("aria-expanded", "true")
        expect(button("Operations")).to_be_focused()
        expect(button("Settings")).to_be_in_viewport(ratio=0.99)
        page.keyboard.press("Escape")
        expect(button("All pages")).to_be_focused()
        expect(button("All pages")).to_have_attribute("aria-expanded", "false")
        page.evaluate("scrollTo(0, 80)")
        before = page.evaluate("scrollY")
        assert before > 0
        page.wait_for_timeout(1050)
        assert page.evaluate("scrollY") == before
        expect(page.locator(".skeleton")).to_have_count(0)
    else:
        data["incidents"] = dict(EMPTY, items=[dict(id=1, status="pending", category="flagged", sighting=ROW)])
        page.get_by_label("Incident status").select_option("pending")
        alert = page.get_by_label("New watchlist alert")
        expect(alert).to_be_visible()
        button("Hide alert").click()
        expect(alert).to_have_count(0)
        page.get_by_label("Camera source").focus()
        data["operations"] = [dict(CAMERA, sequence=2)]
        failures.update(["cameras/1/preview", "sightings"])
        expect(page.get_by_text("Last frame shown.", exact=False)).to_be_visible()
        expect(page.get_by_text("Recent sightings unavailable.", exact=False)).to_be_visible()
        expect(page.locator(".camera-preview img")).to_be_visible()
        expect(page.locator(".recent-camera .sighting")).to_be_visible()
        failures.add("operations")
        expect(page.locator(".feed-status.stale")).to_be_visible()
        page.wait_for_timeout(1650)
        expect(page.locator(".feedback")).to_have_count(3)
        expect(page.locator(".skeleton")).to_have_count(0)
        expect(page.get_by_label("Camera source")).to_be_focused()
        expect(alert).to_have_count(0)
        failures.clear()
        expect(page.locator(".feedback")).to_have_count(0)
    print("Operations, incident filter, camera wall passed", flush=True)
    held["sightings/1/evidence/vehicle"] = []
    tab("Sightings")
    release("sightings/1/evidence/vehicle")
    expect(page.get_by_alt_text("Vehicle evidence")).to_be_visible()
    for _ in range(2):
        button("Refresh").click()
        expect(button("Refresh")).to_be_enabled()
    expect(page.locator('.feedback [role="status"]')).to_have_count(1)
    button("Dismiss notification").click()
    expect(page.locator(".feedback")).to_have_count(0)
    button("Activity").click()
    activity = page.get_by_role("dialog", name="Workspace activity")
    expect(activity.get_by_text("Sightings · Info", exact=True)).to_have_count(1)
    button("Clear activity").click()
    expect(activity.get_by_text("No recent updates.")).to_be_visible()
    page.keyboard.press("Escape")
    expect(button("Activity")).to_be_focused()
    held["sightings"] = []
    button("Refresh").click()
    expect(button("Loading…")).to_be_visible()
    expect(page.get_by_alt_text("Vehicle evidence")).to_be_visible()
    expect(page.locator(".skeleton")).to_have_count(0)
    release("sightings", skeleton=False)
    expect(button("Refresh")).to_be_enabled()
    tab("Plate search")
    data["sightings"] = [ROW, dict(ROW, id=2)]
    held["sightings"] = []
    page.get_by_label("Plate", exact=True).fill("DEMO1")
    button("Search").click()
    release("sightings")
    results = page.locator(".search-result-row")
    expect(results).to_have_count(2)
    expect(results.first).to_be_visible()
    rows = results.evaluate_all("""buttons => buttons.map(button => ({
        tint: getComputedStyle(button).backgroundColor,
        divider: getComputedStyle(button.parentElement).borderBlockStartWidth,
        outline: getComputedStyle(button).borderBlockStartWidth,
    }))""")
    assert [row["divider"] for row in rows] == ["0px", "1px"], rows
    assert all(row["outline"] == "0px" for row in rows), rows
    assert rows[0]["tint"] != rows[1]["tint"], rows
    data["sightings"] = []
    button("Search").click()
    expect(page.get_by_text("No sightings match this plate.")).to_be_visible()
    print("Sightings, dedupe, dismiss and search passed", flush=True)
    tab("Cases")
    held["cases/1"] = []
    unlock()
    expect(page.locator(".case-row")).to_be_visible()
    held["cases"] = []
    tab("Watchlist")
    tab("Cases")
    release("cases")
    page.locator(".case-row").click()
    release("cases/1")
    expect(page.locator("section.case-record")).to_be_visible()
    failures.add("citizen-reports")
    page.get_by_text("Citizen reports", exact=True).click()
    expect(page.get_by_role("alert")).to_be_visible()
    expect(page.get_by_text("No reports awaiting review.")).to_have_count(0)
    failures.clear()
    button("Refresh reports").click()
    expect(page.get_by_text("No reports awaiting review.")).to_be_visible()
    tab("Watchlist")
    held["watchlist"] = []
    unlock()
    release("watchlist")
    expect(page.get_by_text("The watchlist is empty.")).to_be_visible()
    print("Cases, inbox recovery and watchlist passed", flush=True)
    held["traffic"] = []
    tab("Traffic")
    expect(page.locator(".skeleton-traffic")).to_be_visible()
    if mobile:
        if OUTPUT:
            page.screenshot(path=Path(OUTPUT) / "mobile-traffic-loading.png", full_page=True)
        failures.add("traffic")
        release("traffic")
    else:
        expect(button("Retry")).to_be_visible(timeout=10500)
        held.pop("traffic")
    failures.clear()
    button("Retry").click()
    expect(page.get_by_text("Passage summary")).to_be_visible()
    held["traffic"] = []
    button("Last hour").click()
    release("traffic")
    held["traffic/sightings"] = []
    button("West gate, 4 passages").click()
    release("traffic/sightings")
    expect(page.locator(".traffic-drill .sighting")).to_be_visible()
    button("Back to camera totals").click()
    expect(button("West gate, 4 passages")).to_be_focused()
    print("Traffic, retry, drill-down passed", flush=True)
    if mobile:
        button("All pages").click()
    tab("Settings")
    if mobile:
        expect(button("All pages")).to_have_attribute("aria-expanded", "false")
    held["cameras"] = []
    unlock()
    release("cameras")
    expect(page.get_by_text("No cameras configured.", exact=True)).to_be_visible()
    expect(page.get_by_text("2 queued · 0 rejected")).to_be_visible()
    page.get_by_label("Location name", exact=True).fill("Test campus")
    button("Add location").click()
    expect(page.locator('[data-tone="success"]')).to_be_visible()
    if OUTPUT and not mobile:
        page.wait_for_timeout(250)
        page.screenshot(path=Path(OUTPUT) / "settings-feedback.png")
    button("Lock workspace").click()
    page.get_by_text("Report a missing vehicle").click()
    expect(page).to_have_url(SITE + "/report.html")
    for name, value in dict(plate="DEMO1", vehicle_description="Fixture", last_seen_at="2020-01-01T10:00",
                            last_known_location="Test campus", owner_contact="fixture@example.invalid").items():
        page.locator(f'[name="{name}"]').fill(value)
    failures.add("citizen-reports")
    button("Submit report").click()
    expect(page.get_by_role("alert")).to_be_visible()
    failures.clear()
    data["citizen-reports"] = {"receipt": "DEMO-ONLY"}
    button("Submit report").click()
    expect(page.get_by_text("DEMO-ONLY")).to_be_visible()
    assert not errors, errors
    page.close()
    print("Settings and citizen receipt passed", flush=True)


with sync_playwright() as playwright:
    browser = playwright.chromium.launch(executable_path=os.getenv("TRAXIS_TEST_CHROMIUM") or None)
    for mobile in (True, False):
        check(browser, mobile)
    browser.close()
