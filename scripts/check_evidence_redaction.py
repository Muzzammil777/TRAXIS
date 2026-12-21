"""Verify protected, flattened case evidence export from fictional image bytes."""
from hashlib import sha256
from io import BytesIO
import json
import sys
from tempfile import TemporaryDirectory

import httpx
from PIL import Image
from playwright.sync_api import expect, sync_playwright

from check_milestone3 import ROOT, auth, browser_options, database, get, ingest, post, select_case, server, unlock_cases

API = "http://127.0.0.1:8012"
UI = "http://127.0.0.1:5182"


def run_fixture(client, page):
    site = post(client, "locations", "admin", {"name": "Evidence fixture", "latitude": 10.0, "longitude": 77.0})
    camera = post(client, "cameras", "admin", {
        "name": "Redaction camera", "source_type": "mjpeg", "source_ref": "PHONE", "location_id": site["id"],
    })
    report = {
        "plate": "FIXTUREMASK", "vehicle_description": "Fictional car", "reported_at": "2026-02-11T09:00:00Z",
        "last_known_location": "Fixture site", "owner_contact": "fixture@example.test", "contact_verified": True,
    }
    case_id = post(client, "cases", "case", report)["id"]
    other = post(client, "cases", "case", {**report, "plate": "FIXTUREOTHER"})["id"]
    _, sighting = ingest(client, camera, 952, "FIXTUREMASK", 0, captured_at="2026-02-11T09:04:00Z")
    incident = get(client, "incidents", "view")["items"][0]["id"]
    endpoint = f"cases/{case_id}/confirmed-evidence/{sighting}"
    assert client.get(endpoint, headers=auth("case")).status_code == 404
    post(client, f"incidents/{incident}/decision", "review", {"status": "confirmed", "reason": "Fixture verified."})
    assert client.get(endpoint, headers=auth("view")).status_code == 401
    assert client.get(f"cases/{other}/confirmed-evidence/{sighting}", headers=auth("case")).status_code == 404
    original = client.get(endpoint, headers=auth("case"))
    original.raise_for_status()
    assert original.headers["cache-control"] == "private, no-store"
    other_site = post(client, "locations", "admin", {"name": "Second evidence fixture", "latitude": 10.1, "longitude": 77.01})
    other_camera = post(client, "cameras", "admin", {
        "name": "Second redaction camera", "source_type": "mjpeg", "source_ref": "PHONE", "location_id": other_site["id"],
    })
    _, second = ingest(client, other_camera, 953, "FIXTUREMASK", 0, captured_at="2026-02-11T09:08:00Z")
    second_incident = next(row["id"] for row in get(client, "incidents", "view")["items"] if row["sighting"]["id"] == second)
    post(client, f"incidents/{second_incident}/decision", "review", {"status": "confirmed", "reason": "Second fixture verified."})
    page.add_init_script("""
        new MutationObserver(() => {
            const frame = document.querySelector('iframe.case-print-frame');
            if (frame?.contentWindow) frame.contentWindow.print = () => {
                window.printReady = Boolean(frame.contentDocument.querySelector('img')?.naturalWidth);
            };
        }).observe(document, {subtree: true, childList: true});
    """)
    page.goto(UI)
    page.get_by_label("Evidence access token").fill("fixture-view")
    page.get_by_role("button", name="Unlock evidence").click()
    unlock_cases(page)
    select_case(page, case_id)
    page.get_by_text("Redact confirmed evidence", exact=True).click()
    page.get_by_label("Confirmed observation").select_option(str(sighting))
    canvas = page.get_by_label("Evidence redaction preview")
    expect(canvas).to_be_visible()
    page.get_by_role("button", name="Add mask", exact=True).click()
    page.get_by_label("I checked the preview for identifying details.").check()
    page.get_by_role("button", name="Prepare redacted export").click()
    expect(page.get_by_text("Redacted export ready.", exact=False)).to_be_visible()
    with page.expect_download() as image_download:
        page.get_by_role("button", name="Download redacted image").click()
    png = image_download.value.path().read_bytes()
    original_image = Image.open(BytesIO(original.content)).convert("RGB")
    masked = Image.open(BytesIO(png)).convert("RGB")
    assert masked.size == original_image.size
    assert masked.getpixel((1, 1)) == (0, 0, 0)
    assert masked.getpixel((30, 20)) == original_image.getpixel((30, 20))
    with page.expect_download() as manifest_download:
        page.get_by_role("button", name="Download integrity manifest").click()
    manifest = json.loads(manifest_download.value.path().read_bytes())
    assert manifest["original_sha256"] == sha256(original.content).hexdigest()
    assert manifest["redacted_sha256"] == sha256(png).hexdigest()
    assert manifest["sighting_id"] == sighting
    assert client.get(endpoint, headers=auth("case")).content == original.content
    page.get_by_label("Include camera schematic in print").check()
    expect(page.get_by_role("img", name="Confirmed observation schematic")).to_be_visible()
    page.get_by_role("button", name="Print with redacted image").click()
    page.wait_for_function("window.printReady === true")
    report = page.frame_locator("iframe.case-print-frame").locator("main")
    expect(report).to_contain_text(sha256(png).hexdigest())
    expect(report.get_by_role("img", name="Confirmed observation schematic")).to_have_count(1)
    assert report.locator("canvas").evaluate("canvas => Array.from(canvas.getContext('2d').getImageData(0, 0, 1, 1).data)[3]") == 255
    assert "Evidence fixture" not in report.inner_text()
    assert "FIXTUREMASK" not in report.inner_text()
    assert "fixture@example.test" not in report.inner_text()
    page.get_by_role("button", name="Undo last mask").click()
    expect(page.get_by_role("button", name="Download redacted image")).to_have_count(0)


def main():
    backend = [sys.executable, str(ROOT / "scripts/check_milestone3.py"), "--server"]
    frontend = ["node", "node_modules/vite/bin/vite.js", "--host", "127.0.0.1", "--port", "5182", "--strictPort"]
    with TemporaryDirectory(prefix="traxis-redaction-") as evidence, database(evidence) as env:
        env.update(VITE_API_URL=API, TRAXIS_FRONTEND_ORIGIN=UI, TRAXIS_TEST_API_PORT="8012")
        with server(backend, ROOT, env, API + "/api/health"), server(frontend, ROOT / "frontend", env, UI):
            with httpx.Client(base_url=API + "/api/", timeout=15) as client, sync_playwright() as playwright:
                browser = playwright.chromium.launch(**browser_options(), headless=True)
                page = browser.new_page()
                page.route("**/*", lambda route: route.continue_() if route.request.url.startswith((UI + "/", API + "/"))
                           else route.abort())
                run_fixture(client, page)
                browser.close()
    print("Confirmed case scope, irreversible raster masks, export hashes, print content and original preservation passed.")


if __name__ == "__main__":
    main()
