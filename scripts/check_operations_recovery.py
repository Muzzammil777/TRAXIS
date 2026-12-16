"""Browser regression with a synthetic camera and case; no live services needed.

Build the dashboard and serve frontend/dist on port 4173 before running.
Set TRAXIS_TEST_CHROMIUM to use a system Chromium instead of Playwright's.
"""
import asyncio
from base64 import b64decode
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from playwright.async_api import async_playwright, expect


IMAGE = b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAACklEQVR4nGMAAQAABQABDQottAAAAABJRU5ErkJggg==")
CASE_ID = 42
ROW = {
    "id": 101, "camera": "North Gate", "camera_id": 1, "location": "North Gate",
    "latitude": None, "longitude": None, "observed_at": "2026-02-10T04:30:00Z",
    "captured_at": None, "clip_sha256": "fixture", "passage_start_ms": 0, "timestamp_ms": 1000,
    "normalized_plate": "FIXTURE123", "raw_ocr": "FIXTURE123", "read_status": "readable",
    "has_plate_crop": True, "frame_count": 1, "ocr_confidence": .95,
    "plate_confidence": .9, "vehicle_confidence": .9, "elapsed_seconds": None,
}


async def main(recording):
    async with async_playwright() as playwright:
        executable = os.environ.get("TRAXIS_TEST_CHROMIUM")
        browser = await playwright.chromium.launch(executable_path=executable)
        page = await browser.new_page()
        counts = {"operations": 0, "preview": 0, "detail": 0}
        if recording:
            ROW["clip_sha256"] = sha256(recording.read_bytes()).hexdigest()

        async def fixture(route):
            url = urlsplit(route.request.url)
            path = url.path.removeprefix("/api/")
            token = route.request.headers.get("authorization")
            if path == "operations":
                counts["operations"] += 1
                if counts["operations"] == 5:
                    # Leave this request unanswered. The dashboard must time it out itself.
                    return
                camera = {
                    "id": 1, "name": "North Gate", "location_id": 1, "location": "North Gate",
                    "source_type": "mjpeg", "mode": "running", "status": "running",
                    "sample_hz": 1, "revision": 1, "run_id": "run1", "has_image": True,
                    "sequence": counts["operations"], "frame_at": "2026-02-10T04:30:00Z",
                }
                await route.fulfill(json=[camera])
            elif path == "cameras/1/preview":
                counts["preview"] += 1
                if counts["preview"] == 1:
                    # Status advances twice while the first image is still in flight.
                    await asyncio.sleep(1.2)
                await route.fulfill(body=IMAGE, content_type="image/png")
            elif path.startswith("sightings/") and "/evidence/" in path:
                await route.fulfill(body=IMAGE, content_type="image/png")
            elif path == "incidents":
                incident = {
                    "id": 1, "category": "missing", "case_id": CASE_ID, "status": "confirmed",
                    "sighting": ROW, "watchlist_reason": "Synthetic missing case",
                    "case_open": True, "notification_requested": False,
                }
                items = [incident] if url.query == "status=confirmed" else []
                await route.fulfill(json={"items": items, "next_before": None})
            elif path == "cases" or path == f"cases/{CASE_ID}":
                if token != "Bearer fixture-case":
                    await route.fulfill(status=401, json={})
                elif path == "cases":
                    # A linked case need not be in the first page.
                    await route.fulfill(json={"items": [], "next_before": None})
                else:
                    counts["detail"] += 1
                    last = {**ROW, "id": 102, "camera": "East Gate",
                            "observed_at": "2026-02-10T04:32:00Z", "captured_at": "2026-02-10T04:32:00Z",
                            "elapsed_seconds": 120}
                    await route.fulfill(json={
                        "id": CASE_ID, "plate": ROW["normalized_plate"], "vehicle_description": "Fixture car",
                        "reported_at": ROW["observed_at"], "last_known_location": "Parking",
                        "owner_contact": "Fixture contact", "contact_verified_at": ROW["observed_at"],
                        "last_verified_sighting": last, "closed_at": None, "timeline": [ROW, last],
                        "owner_email": None, "email_verified_at": None,
                        "notifications": [], "email_provider_configured": False,
                    })
            elif path == "operations/locations":
                await route.fulfill(json=[{"id": 1, "name": "North Gate"}])
            elif path == "citizen-reports":
                await route.fulfill(json={"items": [], "next_before": None})
            else:
                await route.fulfill(json=[])

        await page.route("**/api/**", fixture)
        await page.goto(os.environ.get("TRAXIS_TEST_UI", "http://127.0.0.1:4173"))
        await page.get_by_label("Evidence access token").fill("fixture-view")
        await page.get_by_role("button", name="Unlock evidence").click()
        frame = page.get_by_role("img", name="North Gate camera frame")
        await expect(frame).to_be_visible()
        await page.wait_for_function("document.querySelector('img[alt=\"North Gate camera frame\"]')?.naturalWidth > 0")
        retry = page.get_by_text("Camera status is unavailable.", exact=False)
        await expect(retry).to_be_visible(timeout=12_000)
        await expect(page.get_by_text("STALE", exact=True)).to_be_visible()
        await expect(frame).to_be_visible()
        await expect(retry).to_have_count(0, timeout=7_000)
        assert counts["operations"] >= 6

        panel = page.get_by_role("complementary", name="Incidents")
        await panel.get_by_label("Incident status").select_option("confirmed")
        await panel.get_by_role("button", name="FIXTURE123", exact=False).click()
        await panel.get_by_role("button", name=f"Open case #{CASE_ID}").click()
        field = page.get_by_label("Case staff access token")
        await expect(field).to_be_visible()
        assert counts["detail"] == 0
        await field.fill("fixture-view")
        await page.get_by_role("button", name="Unlock", exact=True).click()
        await expect(page.get_by_text("Enter a valid access token", exact=False)).to_be_visible()
        assert counts["detail"] == 0
        await field.fill("fixture-case")
        await page.get_by_role("button", name="Unlock", exact=True).click()
        await expect(page.get_by_role("heading", name=f"Case #{CASE_ID}", exact=True)).to_be_visible()
        await expect(page.get_by_role("button", name="1. North Gate", exact=False)).to_have_attribute("aria-pressed", "true")
        await expect(page.get_by_role("heading", name="Sighting #101 · North Gate")).to_be_visible()
        assert counts["detail"] == 1
        async with page.expect_download() as download:
            await page.get_by_role("button", name="Download redacted summary").click()
        file = await download.value
        assert file.suggested_filename == f"traxis-case-{CASE_ID}-redacted.txt"
        contents = (await file.path()).read_text(encoding="utf-8")
        assert "REPLAY · 2026-02-10T04:30:00.000Z" in contents
        assert "LIVE · 2026-02-10T04:32:00.000Z · 120 s" in contents
        assert not any(private in contents for private in (
            "Fixture contact", "FIXTURE123", "North Gate", "East Gate", "Parking", "Fixture car",
        ))
        if recording:
            selected = page.get_by_role("region", name="Selected sighting evidence")
            await selected.get_by_text("Play replay excerpt", exact=True).click()
            chooser = selected.get_by_label("Original replay recording")
            await chooser.set_input_files({"name": "incorrect.webm", "mimeType": "video/webm", "buffer": b"wrong"})
            await expect(selected.get_by_text("This is not the recording", exact=False)).to_be_visible()
            await chooser.set_input_files(recording)
            play = selected.get_by_role("button", name="Play excerpt", exact=True)
            await expect(play).to_be_visible()
            await play.click()
            await page.wait_for_function("document.querySelector('video').currentTime > 0.1")
            await page.wait_for_function("document.querySelector('video').paused && document.querySelector('video').currentTime > 1")
            await page.get_by_role("button", name="2. East Gate", exact=False).click()
            await expect(selected.get_by_text("Play replay excerpt", exact=True)).to_have_count(0)
        await page.get_by_role("button", name="Lock workspace").click()
        await expect(page.get_by_label("Evidence access token")).to_be_visible()
        await browser.close()


if __name__ == "__main__":
    ffmpeg = shutil.which("ffmpeg")
    with TemporaryDirectory() as directory:
        recording = Path(directory) / "synthetic.webm" if ffmpeg else None
        if recording:
            subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", "color=blue:s=96x96:d=2",
                            "-c:v", "libvpx", "-threads", "1", str(recording)], check=True)
        asyncio.run(main(recording))
        print("PASS: camera polling recovery, protected case link, redacted case export")
        print("PASS: matching and playing local replay" if recording else "SKIP: replay playback requires FFmpeg")
