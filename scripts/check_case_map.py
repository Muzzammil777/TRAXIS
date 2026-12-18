"""Check Cases map rendering and selection with isolated browser fixtures."""

import json
import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from check_milestone3 import browser_options, ROOT, jpeg, server


UI = "http://127.0.0.1:5174"
BASEMAP = "https://tiles.openfreemap.org"
PRIVATE_PLATE = "PRIVATE-MAP-PLATE"
PRIVATE_CONTACT = "private-map-owner@example.test"
CASE = 84271


def observation(identifier, camera, lon, lat, minute):
    return {
        "id": identifier, "camera": camera, "longitude": lon, "latitude": lat, "location": camera,
        "captured_at": None, "observed_at": f"2026-12-03T04:{minute:02d}:00Z",
        "elapsed_seconds": 60 if minute != 44 else None, "timestamp_ms": 1000,
        "raw_ocr": PRIVATE_PLATE, "read_status": "readable", "ocr_confidence": .9, "has_plate_crop": True,
    }


ROWS = [
    observation(74301, "North Gate", 78.07, 10.95, 44),
    observation(74302, "East Gate", 78.11, 10.96, 45),
    observation(74303, "Return to North Gate", 78.07, 10.95, 46),
    observation(74304, "Unmapped Gate", None, None, 47),
]
SUMMARY = {"id": CASE, "plate": PRIVATE_PLATE, "reported_at": "2026-12-03T03:00:00Z",
           "last_known_location": "Fixture report location"}
RECORD = dict(SUMMARY, vehicle_description="Fixture car", owner_contact=PRIVATE_CONTACT,
              contact_verified_at=SUMMARY["reported_at"], timeline=ROWS, last_verified_sighting=ROWS[-1],
              owner_email=None, email_verified_at=None, email_verified_by=None, closed_at=None, closed_by=None,
              recovery_verified_at=None, recovery_reason=None, notifications=[], email_provider_configured=False)


def fixture_api(route):
    path = route.request.url.split("/api/", 1)[1]
    if "/evidence/" in path:
        route.fulfill(content_type="image/jpeg", body=jpeg())
    else:
        fixtures = {"cases": {"items": [SUMMARY], "next_before": None}, f"cases/{CASE}": RECORD,
                    "incidents": {"items": [], "next_before": None}}
        route.fulfill(json=fixtures.get(path.split("?", 1)[0], []))


def open_case(page, navigate=True):
    page.route("**/api/**", fixture_api)
    if navigate:
        page.goto(UI)
    page.wait_for_load_state("networkidle")
    page.get_by_label("Evidence access token").fill("fixture-view")
    page.get_by_role("button", name="Unlock evidence").click()
    page.get_by_role("button", name="Cases", exact=True).click()
    page.get_by_label("Case staff access token").fill("fixture-case")
    page.get_by_role("button", name="Unlock", exact=True).click()
    page.get_by_role("region", name="Saved cases").get_by_role("button", name=f"Case #{CASE}", exact=False).click()
    return page.get_by_role("region", name="Confirmed camera sightings")


def check_basemap(browser):
    page = browser.new_page(viewport={"width": 1400, "height": 1100})
    requests = []
    page.on("request", lambda request: requests.append(request) if request.url.startswith(BASEMAP) else None)
    page.on("requestfailed", lambda req: print("Basemap request failed:", req.failure, req.url, flush=True)
            if req.url.startswith(BASEMAP) else None)
    page.goto(UI)
    page.evaluate(r"""async () => {
      const code = await (await fetch('/src/caseMap.tsx')).text();
      const modulePath = code.split('"').find(value => value.startsWith('/') &&
        (value.includes('/maplibre-gl.js') || value.includes('/maplibre-gl.mjs')));
      if (!modulePath) throw new Error('MapLibre import unavailable for browser assertions');
      const {Map} = await import(modulePath);
      const control = Map.prototype.addControl;
      Map.prototype.addControl = function (...parameters) {
        window.caseMapFixture = this;
        return control.apply(this, parameters);
      };
    }""")
    timeline = open_case(page, navigate=False)
    map_region = timeline.get_by_role("figure", name="Confirmed camera positions")
    expect(map_region.locator("canvas")).to_be_visible(timeout=30000)
    expect(map_region.get_by_text("OpenFreeMap", exact=True)).to_be_visible(timeout=30000)
    features = page.wait_for_function("""() => {
      const map = window.caseMapFixture;
      if (!map?.isStyleLoaded()) return false;
      const features = map.queryRenderedFeatures();
      const streets = features.filter(f => f.sourceLayer === 'transportation' && f.geometry.type.includes('Line'));
      const localities = [...new Set(features.filter(f => f.sourceLayer === 'place' && f.layer.type === 'symbol')
        .map(f => f.properties['name:en'] || f.properties.name).filter(Boolean))];
      return streets.length && localities.length ? {streets: streets.length, localities} : false;
    }""", timeout=45000).json_value()
    expect(map_region.get_by_role("status")).to_have_count(0, timeout=20000)
    print("Rendered road features and locality labels at the fixture coordinates:", json.dumps(features))
    if output := os.getenv("TRAXIS_MAP_SCREENSHOT"):
        map_region.screenshot(path=Path(output))

    markers = map_region.get_by_role("group", name="Sightings at the same camera position")
    expect(markers.get_by_role("button")).to_have_count(2)
    expect(map_region.locator(".map-pin")).to_have_count(3)
    for index, name in ((1, "North Gate"), (3, "Return to North Gate")):
        markers.get_by_role("button", name=f"Sighting {index}: {name}", exact=True).click()
        expect(timeline.get_by_role("button", name=f"{index}. {name}", exact=False)).to_have_attribute("aria-pressed", "true")
        evidence = timeline.get_by_role("region", name="Selected sighting evidence")
        expect(evidence.get_by_role("heading", name=f"Sighting #{ROWS[index-1]['id']}", exact=False)).to_be_visible()
        expect(evidence.get_by_role("img", name="Vehicle evidence")).to_be_visible()
        expect(evidence.get_by_role("img", name="License plate crop")).to_be_visible()
    timeline.get_by_role("button", name="2. East Gate", exact=False).click()
    page.wait_for_function("""() => {
      const {lng, lat} = window.caseMapFixture.getCenter();
      return Math.abs(lng - 78.11) < .00001 && Math.abs(lat - 10.96) < .00001;
    }""")
    expect(map_region.get_by_role("button", name="Sighting 2: East Gate")).to_have_attribute("aria-pressed", "true")
    timeline.get_by_role("button", name="4. Unmapped Gate", exact=False).click()
    expect(timeline.get_by_text("Camera location not mapped", exact=True)).to_be_visible()
    expect(timeline.get_by_role("heading", name="Sighting #74304", exact=False)).to_be_visible()

    assert requests
    for req in requests:
        headers = req.all_headers()
        assert "authorization" not in headers and "referer" not in headers and "cookie" not in headers
        assert all(value not in req.url for value in (PRIVATE_PLATE, PRIVATE_CONTACT, "84271", "74304"))
    page.close()


def check_fallback(browser, graphics_disabled=False):
    page = browser.new_page()
    if not graphics_disabled:
        page.route(f"{BASEMAP}/**", lambda route: route.abort())
    timeline = open_case(page)
    message = "This browser could not use WebGL" if graphics_disabled else "Basemap unavailable"
    expect(timeline.get_by_role("figure", name="Confirmed camera positions").get_by_role("status")).to_contain_text(
        message, timeout=22000)
    timeline.get_by_role("button", name="1. North Gate", exact=False).click()
    expect(timeline.get_by_role("region", name="Selected sighting evidence").get_by_role("img", name="Plate crop", exact=False)).to_be_visible()
    page.close()


def main():
    env = dict(os.environ, VITE_API_URL=UI, VITE_CASE_MAP_STYLE_URL=f"{BASEMAP}/styles/liberty",
               VITE_CASE_MAP_CENTER="", VITE_CASE_MAP_ZOOM="")
    command = ["node", "node_modules/vite/bin/vite.js", "--host", "127.0.0.1", "--port", "5174", "--strictPort"]
    with server(command, ROOT / "frontend", env, UI), sync_playwright() as playwright:
        browser = playwright.chromium.launch(**browser_options(), headless=True, args=["--enable-unsafe-swiftshader"])
        check_basemap(browser)
        check_fallback(browser)
        browser.close()
        browser = playwright.chromium.launch(**browser_options(), headless=True, args=["--disable-webgl"])
        check_fallback(browser, graphics_disabled=True)
        browser.close()
    print("Cases map selection, overlapping pins, unmapped sighting, privacy, and both fallback checks passed.")


if __name__ == "__main__":
    main()
