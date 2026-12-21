"""Exercise historical matches and the isolated Settings demo with fictional data."""
from pathlib import Path
import os
import sys
from tempfile import TemporaryDirectory

import httpx
from playwright.sync_api import expect, sync_playwright

from check_milestone3 import API, ROOT, UI, auth, browser_options, database, get, ingest, post, select_case, server, unlock_cases


def setup_investigation(client):
    place = post(client, "locations", "admin", {"name": "Fixture campus"})
    camera = post(client, "cameras", "admin", {
        "name": "Fixture Camera", "source_type": "mjpeg", "source_ref": "PHONE", "location_id": place["id"],
    })
    replay = post(client, "cameras", "admin", {
        "name": "Untimed fixture", "source_type": "replay", "source_ref": "fixture.mp4", "location_id": place["id"],
    })
    plate = "DEMO4826"
    window = {"start": "2026-02-10T10:00:03Z", "end": "2026-02-10T10:10:00Z"}
    _, first = ingest(client, camera, 501, plate, 0, captured_at=window["start"])
    _, second = ingest(client, camera, 502, plate, 0, captured_at="2026-02-10T10:04:05Z")
    _, other = ingest(client, camera, 503, "DEMO4828", 0, captured_at="2026-02-10T10:05:00Z")
    _, untimed = ingest(client, replay, 504, plate, 0)
    ingest(client, camera, 505, plate, 0, captured_at=window["end"])
    record = post(client, "cases", "case", {
        "plate": plate, "vehicle_description": "Fictional hatchback", "reported_at": "2026-02-10T10:20:00Z",
        "last_known_location": "Fixture campus", "owner_contact": "fixture@example.test", "contact_verified": True,
        "investigation": window,
    })
    path = f"investigations/{record['id']}"
    assert client.get(path, headers=auth("view")).status_code == 401
    search_id = get(client, path, "case")["items"][0]["id"]
    search = f"{path}/{search_id}"
    assert [row["sighting_id"] for row in get(client, search, "case")["items"]] == [first, second]
    assert [row["id"] for row in get(client, f"{search}?untimed=true", "case")["items"]] == [untimed]
    assert get(client, f"cases/{record['id']}", "case")["timeline"] == []
    _, delayed = ingest(client, camera, 506, plate, 0, captured_at="2026-02-10T10:06:00Z")
    rows = get(client, search, "case")["items"]
    assert [row["sighting_id"] for row in rows] == [first, second, delayed]
    post(client, f"incidents/{rows[-1]['incident_id']}/decision", "review",
         {"status": "dismissed", "reason": "Different bumper on the fixture."})
    followup = post(client, path, "case", dict(window, pattern="DEMO482?", camera_id=camera["id"]))["id"]
    all_matches = get(client, f"{path}/{followup}", "case")["items"]
    assert [row["sighting_id"] for row in all_matches] == [first, second, other, delayed]
    assert all_matches[-1]["status"] == "dismissed"
    assert all_matches[1]["incident_id"] == rows[1]["incident_id"]
    assert not get(client, f"cases/{record['id']}", "case")["notifications"]
    return record["id"], first, second


def check_historical_ui(page, case_id, first, second, client):
    unlock_cases(page)
    select_case(page, case_id)
    page.get_by_text("Historical investigation", exact=True).click()
    for sighting_id in (second, first):
        page.get_by_role("button", name=f"Compare sighting #{sighting_id}", exact=True).click()
    panel = page.get_by_role("region", name="Evidence comparison")
    panel.get_by_label("Review access token").first.fill("fixture-review")
    panel.get_by_role("button", name="Unlock", exact=True).first.click()
    panel.get_by_label("Decision reason").first.fill("Camera B fixture verified.")
    panel.get_by_role("button", name="Confirm sighting", exact=True).first.click()
    expect(panel.get_by_role("button", name="Confirm sighting", exact=True)).to_have_count(1)
    panel.get_by_label("Decision reason").fill("Camera A fixture verified.")
    panel.get_by_role("button", name="Confirm sighting", exact=True).click()
    expect(panel.get_by_role("button", name="Confirm sighting", exact=True)).to_have_count(0)
    case = get(client, f"cases/{case_id}", "case")
    assert [row["id"] for row in case["timeline"]] == [first, second]
    assert case["timeline"][1]["elapsed_seconds"] == 242 and not case["notifications"]


def check_demo(page, output, reduced_motion, stage=lambda: None):
    page.get_by_role("button", name="Settings", exact=True).click()
    page.get_by_label("Administrator access token").fill("fixture-admin")
    page.get_by_role("button", name="Unlock", exact=True).click()
    expect(page.get_by_role("switch", name="Demo Mode")).to_be_visible()
    demo_requests = []

    def during_demo(request):
        if "/api/" in request.url or not request.url.startswith(UI + "/"):
            demo_requests.append(request.url)


    # Let Settings finish loading before counting any request made by the demo.
    expect(page.get_by_role("heading", name="Camera setup", exact=True)).to_be_visible()
    page.clock.install()
    switch = page.get_by_role("switch", name="Demo Mode")
    switch.evaluate("""button => {
        const fetchLive = window.fetch.bind(window)
        window.demoApiRequests = []
        button.addEventListener('click', () => {
            window.fetch = (target, options) => {
                const url = new URL(target instanceof Request ? target.url : target, location.href)
                if (url.pathname.startsWith('/api/')) window.demoApiRequests.push(url.pathname)
                return fetchLive(target, options)
            }
        }, { capture: true, once: true })
    }""")
    switch.click()
    page.on("request", during_demo)
    expect(page.get_by_text("DEMO MODE", exact=True)).to_be_visible()
    expect(page.locator(".demo-wall video")).to_have_count(4)
    if reduced_motion == "no-preference":
        page.wait_for_function("Array.from(document.querySelectorAll('video')).every(video => video.currentTime > 0)")
    page.screenshot(path=output / f"demo-operations-{reduced_motion}.png" if output else None)
    stage()
    page.clock.fast_forward(25_000)
    expect(page.get_by_role("heading", name="Citizen report")).to_be_visible()
    stage()
    page.clock.fast_forward(20_000)
    expect(page.get_by_text("Decision 1 of 3", exact=False)).to_be_visible()
    page.clock.fast_forward(90_000)
    expect(page.get_by_role("button", name="Continue", exact=True)).to_be_disabled()
    stage()
    page.get_by_label("10:00 to 10:20", exact=False).check()
    page.get_by_role("button", name="Continue", exact=True).click()
    for _ in range(2):
        page.get_by_role("button", name="Next", exact=True).click()
    stage()
    for camera, decision in [("B", "Confirm"), ("A", "Confirm"), ("C", "Dismiss"), ("D", "Dismiss")]:
        page.get_by_role("button", name=f"{decision} Camera {camera}", exact=True).click()
    page.get_by_role("button", name="Continue", exact=True).click()
    page.get_by_role("button", name="Pin 2, Camera B").click()
    expect(page.get_by_role("img", name="Camera B evidence")).to_be_visible()
    expect(page.get_by_text("4m 02s between verified observations.")).to_be_visible()
    page.screenshot(path=output / f"demo-map-{reduced_motion}.png" if output else None)
    stage()
    page.get_by_role("button", name="Next", exact=True).click()
    expect(page.get_by_text("East Gate coverage gap")).to_be_visible()
    stage()
    page.get_by_role("button", name="Next", exact=True).click()
    assert page.locator(".traffic-totals dd").all_text_contents() == ["4", "2", "1"]
    stage()
    page.get_by_role("button", name="Next", exact=True).click()
    page.get_by_role("button", name="Next", exact=True).click()
    expect(page.get_by_role("button", name="Finish demo")).to_be_disabled()
    page.get_by_label("Verify recovery and close", exact=False).check()
    page.get_by_role("button", name="Finish demo").click()
    expect(page.get_by_text("Fictional case closed")).to_be_visible()
    stage()
    page.clock.fast_forward(220_000)
    expect(page.get_by_role("button", name="Replay", exact=True)).to_be_visible()
    page.get_by_role("button", name="Replay", exact=True).click()
    expect(page.get_by_role("heading", name="Operations")).to_be_visible()
    page.remove_listener("request", during_demo)
    demo_requests.extend(page.evaluate("window.demoApiRequests"))
    assert not demo_requests, demo_requests
    page.get_by_role("switch", name="Demo Mode").click()
    expect(page.get_by_role("heading", name="Settings")).to_be_visible()


def main():
    backend = [sys.executable, str(ROOT / "scripts/check_milestone3.py"), "--server"]
    frontend = ["node", "node_modules/vite/bin/vite.js", "--host", "127.0.0.1", "--port", "5174", "--strictPort"]
    output = Path(os.environ["TRAXIS_SCREENSHOTS"]) if os.getenv("TRAXIS_SCREENSHOTS") else None
    recording = Path(os.environ["TRAXIS_DEMO_RECORDING"]) if os.getenv("TRAXIS_DEMO_RECORDING") else None
    if recording:
        recording.parent.mkdir(parents=True, exist_ok=True)
    if output:
        output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="traxis-investigation-") as evidence, database(evidence) as env:
        with server(backend, ROOT, env, API + "/api/health"), server(frontend, ROOT / "frontend", env, UI):
            with httpx.Client(base_url=API + "/api/", timeout=15) as client, sync_playwright() as playwright:
                case_id, first, second = setup_investigation(client)
                browser = playwright.chromium.launch(**browser_options(), headless=True)
                for reduced_motion in ("no-preference", "reduce"):
                    width = 1440 if reduced_motion == "no-preference" else 390
                    page = browser.new_page(viewport={"width": width, "height": 900}, reduced_motion=reduced_motion)
                    page.route("**/*", lambda route: route.continue_() if route.request.url.startswith((UI + "/", API + "/"))
                               else route.abort())
                    page.goto(UI)
                    page.get_by_label("Evidence access token").fill("fixture-view")
                    page.get_by_role("button", name="Unlock evidence").click()
                    if reduced_motion == "no-preference":
                        check_historical_ui(page, case_id, first, second, client)
                    check_demo(page, output, reduced_motion)
                    page.close()
                if recording:
                    # A fresh context records only the fictional walkthrough. Give
                    # each verified scene real screen time for the backup video.
                    with TemporaryDirectory(prefix="traxis-demo-video-") as video_dir:
                        context = browser.new_context(viewport={"width": 1440, "height": 900},
                                                      record_video_dir=video_dir,
                                                      record_video_size={"width": 1440, "height": 900})
                        page = context.new_page()
                        page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(
                            (UI + "/", API + "/")) else route.abort())
                        page.goto(UI)
                        page.get_by_label("Evidence access token").fill("fixture-view")
                        page.get_by_role("button", name="Unlock evidence").click()
                        check_demo(page, output, "no-preference", stage=lambda: page.wait_for_timeout(2100))
                        video = page.video
                        context.close()
                        video.save_as(recording)
                browser.close()
    print("Historical backfill, late ingest, dedupe, ordered review and isolated Settings demo passed.")


if __name__ == "__main__":
    main()
