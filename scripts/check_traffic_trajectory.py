"""Check Traffic and Cases with deterministic fixtures and the normal app."""

import re
import sys
from argparse import ArgumentParser
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import expect, sync_playwright

from check_milestone3 import browser_options, API, ROOT, UI, auth, database, get, ingest, post, select_case, server, unlock_cases


START = "2026-02-10T10:00:03+05:30"
END = "2026-02-10T10:30:00+05:30"
X = "FIXTUREX"
Y = "FIXTUREY"
MAP_URL = UI + "/fixture-map.json"
MAP_STYLE = {
    "version": 8,
    "sources": {},
    "layers": [{"id": "fixture-background", "type": "background",
                "paint": {"background-color": "#223a46"}}],
}


def totals(client, start=START, end=END, mode="all"):
    reply = client.get("traffic", headers=auth("view"), params={"start": start, "end": end, "mode": mode})
    reply.raise_for_status()
    return reply.json()


def fixture_images(camera, reading):
    images = {}
    for kind, message in (("vehicle", camera["name"]), ("plate", reading)):
        if not message:
            continue
        canvas = Image.new("RGB", (500, 230 if kind == "vehicle" else 150), "#26343a")
        draw = ImageDraw.Draw(canvas)
        draw.text((20, 20), "SYNTHETIC TEST EVIDENCE", fill="#a7b9bf", font=ImageFont.load_default(size=22))
        draw.text((20, 65), message, fill="#78e4d8", font=ImageFont.load_default(size=46))
        image = BytesIO()
        canvas.save(image, format="JPEG")
        images[kind] = (f"{kind}.jpg", image.getvalue(), "image/jpeg")
    return images


def seed(client):
    cameras = []
    for index, (name, live, position) in enumerate([
        ("Camera A", False, (10.951, 78.076)),
        ("Camera B", True, (10.961, 78.097)),
        ("Camera C", False, None),
        ("Camera D", True, (10.970, 78.105)),
        ("Intermediate camera", False, (10.956, 78.086)),
    ]):
        location = {"name": f"Fixture {name}"}
        if position:
            location.update(latitude=position[0], longitude=position[1])
        place = post(client, "locations", "admin", location)
        cameras.append(post(client, "cameras", "admin", {
            "name": name, "location_id": place["id"], "source_type": "mjpeg" if live else "replay",
            "source_ref": "PHONE" if live else "fixture.mp4",
            "recording_started_at": None if live else "2026-02-10T10:00:00+05:30",
        }))
    a, b, c, d, intermediate = cameras
    for origin, destination in ((a, intermediate), (intermediate, b)):
        post(client, "camera-links", "admin", {"from_camera_id": origin["id"], "to_camera_id": destination["id"]})
    cases = [post(client, "cases", "case", {
        "plate": plate, "vehicle_description": "Fictional test vehicle", "reported_at": "2026-02-10T09:00:00+05:30",
        "last_known_location": "Fixture report desk", "owner_contact": "Fictional contact", "contact_verified": True,
    })["id"] for plate in (X, Y, "FIXTUREEMPTY")]
    first = ingest(client, a, 601, X, 3_000, images=fixture_images(a, X))[1]
    second = ingest(client, b, 602, X, 1_000, captured_at="2026-02-10T10:04:05+05:30", images=fixture_images(b, X))[1]
    unmapped = ingest(client, c, 603, Y, 600_000, images=fixture_images(c, Y))[1]
    unreadable = ingest(client, d, 604, None, 1_000, captured_at="2026-02-10T10:12:00+05:30",
                        read_status="unreadable")[1]
    ingest(client, a, 605, "FIXTURELOW", 1_800_000, read_status="uncertain")
    incidents = {row["sighting"]["id"]: row["id"] for row in get(client, "incidents", "view")["items"]}
    for sighting in (second, first, unmapped):
        post(client, f"incidents/{incidents[sighting]}/decision", "review", {
            "status": "confirmed", "reason": "Evidence confirmed in fixture.",
        })
    print(f"Fixture confirmed Camera B (sighting #{second}) before Camera A (sighting #{first}).")
    return cameras, cases, (first, second, unmapped, unreadable)


def check_api(client, cameras, cases, sightings):
    path = f"sightings/{sightings[0]}/corrections"
    change = {"plate": "SYNTH901", "reason": "Synthetic reviewer example", "previous_id": None}
    assert client.post(path, headers=auth("view"), json=change).status_code == 401
    before = post(client, path, "review", change)[0]
    assert before["original"] == X and before["corrected"] == "SYNTH901"
    assert client.post(path, headers=auth("review"), json=change).status_code == 409
    revisions = post(client, path, "review", dict(change, previous_id=before["id"], plate=X))
    assert [row["corrected"] for row in revisions] == [X, "SYNTH901"]
    assert get(client, f"sightings/{sightings[0]}", "view")["raw_ocr"] == X
    assert [row["id"] for row in get(client, "cases?plate=fix-turex&status=open", "case")["items"]] == cases[:1]
    assert not get(client, "cases?status=closed", "case")["items"]
    report = totals(client)
    assert report["totals"] == {"passages": 4, "distinct_readable": 2, "unreadable": 1, "uncertain": 0}
    assert {row["name"]: row["passages"] for row in report["cameras"]} == {
        "Camera A": 1, "Camera B": 1, "Camera C": 1, "Camera D": 1, "Intermediate camera": 0,
    }
    assert report["hourly"] == [{"hour": "2026-02-10T04:00:00+00:00", "passages": 4}]
    assert totals(client, start="2026-02-10T10:00:04+05:30")["totals"]["passages"] == 3
    extra = totals(client, end="2026-02-10T10:30:01+05:30")["totals"]
    assert extra == {"passages": 5, "distinct_readable": 2, "unreadable": 1, "uncertain": 1}
    assert totals(client, mode="live")["totals"] == {
        "passages": 2, "distinct_readable": 1, "unreadable": 1, "uncertain": 0,
    }
    assert totals(client, mode="replay")["totals"] == {
        "passages": 2, "distinct_readable": 2, "unreadable": 0, "uncertain": 0,
    }
    assert client.get("traffic", headers=auth("view"), params={"start": END, "end": END}).status_code == 422
    case = get(client, f"cases/{cases[0]}", "case")
    assert [row["id"] for row in case["timeline"]] == list(sightings[:2])
    assert case["timeline"][1]["elapsed_seconds"] == 242 and case["timeline"][1]["network_status"] == "compatible"
    assert case["last_verified_sighting"]["id"] == sightings[1] and not case["notifications"]
    assert get(client, f"cases/{cases[1]}", "case")["timeline"][0]["latitude"] is None
    assert not get(client, f"cases/{cases[2]}", "case")["timeline"]
    for camera, sighting in zip(cameras, sightings):
        params = {"start": START, "end": END, "mode": "all", "camera_id": camera["id"]}
        response = client.get("traffic/sightings", params=params, headers=auth("view"))
        response.raise_for_status()
        assert [row["id"] for row in response.json()["items"]] == [sighting]
    assert client.get("traffic/sightings", params=params).status_code == 401
    print("Fixture API passed: 4 / 2 / 1, hourly and window boundaries, source filtering, and reverse review order.")


def check_ui(page, cases, sightings, output):
    def local_only(route):
        url = route.request.url
        if url == MAP_URL:
            route.fulfill(json=MAP_STYLE)
        elif url.startswith((UI + "/", API + "/")):
            route.continue_()
        else:
            route.abort()

    page.route("**/*", local_only)
    page.goto(UI)
    page.wait_for_load_state("networkidle")
    page.get_by_label("Evidence access token").fill("fixture-view")
    page.get_by_role("button", name="Unlock evidence").click()
    traffic = page.get_by_role("button", name="Traffic", exact=True)
    traffic.click()
    form = page.get_by_role("region", name="Traffic filters")
    expect(form.get_by_role("button", name="Apply filters")).to_be_enabled()
    start, end = "2026-02-10T10:00:03", "2026-02-10T10:30:00"
    expect(form.get_by_text(re.compile(r"Asia/(Kolkata|Calcutta)"))).to_be_visible()
    summary = page.get_by_role("region", name="Traffic totals")

    def window(mode, values, until=end):
        form.get_by_label("From", exact=True).fill(start)
        form.get_by_label("To", exact=True).fill(until)
        form.get_by_label("Source", exact=True).select_option(mode)
        form.get_by_role("button", name="Apply filters").click()
        for label, value in zip(("Passages", "Distinct readable plates", "Unreadable passages"), values):
            expect(summary.get_by_text(label, exact=True).locator("..").locator("dd").first).to_have_text(str(value))

    window("live", (2, 1, 1))
    window("replay", (2, 2, 0))
    window("all", (5, 2, 1), until="2026-02-10T10:30:01")
    expect(summary.get_by_text("Uncertain reads", exact=True).locator("..").locator("dd").first).to_have_text("1")
    window("all", (4, 2, 1))
    summary.get_by_role("button", name="Compare previous period").click()
    expect(summary.get_by_text("Previous passages", exact=True).locator("..")).to_contain_text("0 (+4 change)")
    with page.expect_download() as csv:
        summary.get_by_role("button", name="Download totals CSV").click()
    totals_csv = csv.value.path().read_text(encoding="utf-8")
    assert '"total","","4","2","1","0"' in totals_csv and X not in totals_csv and Y not in totals_csv
    summary.get_by_role("button", name="Hide comparison").click()
    chart = page.get_by_role("region", name="Passages per camera")
    for name in ("Camera A", "Camera B", "Camera C", "Camera D"):
        expect(chart.get_by_role("button", name=f"{name}, 1 passage", exact=True)).to_be_visible()
    hourly = page.get_by_role("region", name="Hourly volume")
    bucket = hourly.locator("time").filter(has_text="10:00")
    expect(bucket).to_have_attribute("datetime", "2026-02-10T04:30:03.000Z")
    expect(bucket.locator("..").locator("strong")).to_have_text("4")
    expect(hourly.get_by_label("Show hours with zero passages")).not_to_be_checked()
    if output:
        page.screenshot(path=output / "traffic-fixture.png")
    chart.get_by_role("button", name="Camera B, 1 passage", exact=True).click()
    drill = page.get_by_role("region", name="Counted sightings")
    drill.get_by_role("button", name=f"Sighting #{sightings[1]}", exact=False).click()
    expect(page.get_by_role("region", name="Selected vehicle").get_by_role("img", name="Vehicle evidence")).to_be_visible()
    page.get_by_role("button", name="Back to Traffic").click()
    expect(form.get_by_label("From", exact=True)).to_have_value(start)
    expect(form.get_by_label("To", exact=True)).to_have_value(re.compile(r"^2026-02-10T10:30(?::00)?$"))
    expect(form.get_by_label("Source", exact=True)).to_have_value("all")
    expect(drill.get_by_role("heading", name="Camera B sightings")).to_be_visible()

    page.get_by_role("button", name="Plate search", exact=True).click()
    page.get_by_label("Plate", exact=True).fill(X)
    page.get_by_role("button", name="Search", exact=True).click()
    plate_map = page.get_by_role("region", name="Plate sighting map")
    expect(plate_map.get_by_text("4 min 2 sec since pin 1", exact=True)).to_be_visible()
    map_figure = plate_map.get_by_role("figure", name="Recorded camera positions")
    expect(map_figure.get_by_role("button", name="Sighting 2: Camera B")).to_be_visible()
    expect(map_figure.get_by_role("status")).to_have_count(0, timeout=20000)
    plate_map.get_by_role("button", name="Sighting 1: Camera A", exact=True).click()
    plate_map.get_by_role("button", name="Sighting 2: Camera B", exact=True).click()
    screenshot = plate_map.screenshot(path=output / "plate-map.png" if output else None)
    # The fixture basemap has a single background color, so teal pixels inside
    # the middle of the canvas confirm that the connection actually rendered.
    image = Image.open(BytesIO(screenshot)).convert("RGB")
    canvas = map_figure.bounding_box()
    region = plate_map.bounding_box()
    left = canvas["x"] - region["x"]
    top = canvas["y"] - region["y"]
    center = image.crop((int(left + canvas["width"] * .4), int(top + canvas["height"] * .25),
                         int(left + canvas["width"] * .6), int(top + canvas["height"] * .75)))
    assert any(g > 120 and b > 110 and r < 45 for r, g, b in center.getdata()), "Map connection is missing"
    plate_map.get_by_role("button", name=f"Open sighting #{sightings[1]}").click()
    expect(page.get_by_role("region", name="Selected vehicle").get_by_role("heading", name="Camera B")).to_be_visible()
    page.get_by_role("button", name="Back to Plate search").click()
    expect(plate_map.get_by_role("button", name="Sighting 2: Camera B")).to_have_attribute("aria-pressed", "true")
    unlock_cases(page)
    select_case(page, cases[0])
    expect(page.get_by_text("Last verified camera sighting", exact=True).locator("..")).to_contain_text("Camera B")
    timeline = page.get_by_role("region", name="Confirmed camera sightings")
    map_region = timeline.get_by_role("figure", name="Confirmed camera positions")
    expect(map_region.get_by_role("status")).to_have_count(0, timeout=20000)
    expect(timeline.get_by_text("4 min 2 sec", exact=True)).to_be_visible()
    expect(timeline.get_by_text("Compatible with the configured network", exact=True)).to_be_visible()
    row_a = timeline.get_by_role("button", name="1. Camera A", exact=False)
    row_b = timeline.get_by_role("button", name="2. Camera B", exact=False)
    expect(timeline.locator("ol button").nth(0)).to_contain_text("1. Camera A")
    expect(timeline.locator("ol button").nth(1)).to_contain_text("2. Camera B")
    expect(row_a).to_contain_text("10:00:03")
    expect(row_b).to_contain_text("10:04:05")
    pin = timeline.get_by_role("button", name="Sighting 2: Camera B", exact=True)
    row_a.click()
    expect(timeline.get_by_role("region", name="Selected sighting evidence")
           .get_by_role("heading", name=f"Sighting #{sightings[0]}", exact=False)).to_be_visible()
    with page.expect_response(lambda reply: reply.request.method == "GET" and
                              reply.url.endswith(f"/sightings/{sightings[1]}/evidence/vehicle")) as captured:
        pin.click(timeout=20_000)
    assert captured.value.ok
    assert captured.value.headers["content-type"] == "image/jpeg"
    evidence = timeline.get_by_role("region", name="Selected sighting evidence")
    expect(evidence.get_by_role("heading", name=f"Sighting #{sightings[1]}", exact=False)).to_contain_text("Camera B")
    expect(evidence.get_by_role("img", name="Vehicle evidence")).to_be_visible()
    expect(evidence.get_by_role("img", name="Vehicle evidence")).to_have_js_property("naturalWidth", 500)
    expect(row_b).to_have_attribute("aria-pressed", "true")
    expect(pin).to_have_attribute("aria-pressed", "true")
    expect(evidence.get_by_role("img", name="License plate crop")).to_be_visible()
    if output:
        page.evaluate("window.scrollTo(0, 0)")
        page.screenshot(path=output / "cases-fixture.png")
        timeline.screenshot(path=output / "case-pin-2-fixture.png")
    select_case(page, cases[1])
    expect(timeline.get_by_text("Camera location not mapped", exact=True)).to_be_visible()
    select_case(page, cases[2])
    expect(page.get_by_text("No confirmed camera sighting yet", exact=True)).to_be_visible()
    print("Fixture browser passed: Asia/Kolkata input, camera counts, timeline, selected pin and matching evidence.")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    backend = [sys.executable, str(ROOT / "scripts/check_milestone3.py"), "--server"]
    frontend = ["node", "node_modules/vite/bin/vite.js", "--host", "127.0.0.1", "--port", "5174", "--strictPort"]
    with TemporaryDirectory(prefix="traxis-ui-") as evidence, database(evidence) as env:
        env.update(VITE_CASE_MAP_STYLE_URL=MAP_URL, VITE_CASE_MAP_CENTER="", VITE_CASE_MAP_ZOOM="",
                   TRAXIS_TEST_API_PORT="8002")
        with server(backend, ROOT, env, API + "/api/health"), server(frontend, ROOT / "frontend", env, UI):
            with httpx.Client(base_url=API + "/api/", timeout=15) as client:
                cameras, cases, sightings = seed(client)
                check_api(client, cameras, cases, sightings)
                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch(**browser_options(), headless=True)
                    page = browser.new_page(timezone_id="Asia/Kolkata", viewport={"width": 1366, "height": 900},
                                            service_workers="block")
                    check_ui(page, cases, sightings, args.screenshots)
                    browser.close()


if __name__ == "__main__":
    main()
