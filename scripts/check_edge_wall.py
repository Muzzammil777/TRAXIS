"""Smoke-test the built Operations wall with only local assets and synthetic responses."""
from pathlib import Path
from shutil import which
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"
SOURCES = [("Handset", "phone", "PHONE"), ("Clip", "replay", "REPLAY"), ("Stream", "mjpeg", "LIVE")]


def check():
    calls = []
    rows = [dict(id=i, name=name, source_type=kind, revision=0, mode="running", status="waiting",
                 location="Lab", location_id=1, sample_hz=1)
            for i, (name, kind, _) in enumerate(SOURCES, 1)]

    def serve(route):
        url = urlsplit(route.request.url)
        if url.hostname != "127.0.0.1":
            return route.abort()
        if url.path.startswith("/api/"):
            calls.append(url.path)
            return route.fulfill(json=rows if url.path == "/api/operations" else [],
                                 headers={"Access-Control-Allow-Origin": "*",
                                          "Access-Control-Allow-Headers": "Authorization,Content-Type"})
        path = (DIST / (url.path.strip("/") or "index.html")).resolve()
        if path.is_relative_to(DIST) and path.is_file():
            return route.fulfill(path=path)
        route.abort()

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=which("chromium"), headless=True)
        page = browser.new_page(service_workers="block")
        page.route("**/*", serve)
        page.goto("http://127.0.0.1:5175/")
        page.get_by_label("Evidence access token").fill("synthetic-view")
        page.get_by_role("button", name="Unlock evidence").click()
        for name, _, label in SOURCES:
            tile = page.get_by_role("region", name=name, exact=True)
            expect(tile.get_by_text(label, exact=True)).to_be_visible()
        selector = page.get_by_role("combobox", name="Camera source")
        selector.select_option("live")
        expect(page.get_by_role("region", name="Clip", exact=True)).to_have_count(0)
        expect(page.get_by_role("region", name="Stream", exact=True)).to_be_visible()
        expect(page.get_by_role("region", name="Handset", exact=True)).to_be_visible()
        selector.select_option("phone")
        expect(page.get_by_text("Phone source. Preview disabled.")).to_be_visible()
        expect(page.get_by_role("region", name="Stream", exact=True)).to_have_count(0)
        assert "/api/cameras/1/preview" not in calls
        browser.close()
    print("PASS: Operations sign-in, phone/MJPEG/replay tiles, live and phone filters, no phone preview request")


if __name__ == "__main__":
    check()
