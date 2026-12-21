"""Test named-staff photo search, private results and leased indexing in isolation."""
from base64 import b64decode
from io import BytesIO
import json
import os
import subprocess
import sys
from tempfile import TemporaryDirectory

import httpx
from PIL import Image
from playwright.sync_api import expect, sync_playwright
import psycopg

from check_milestone3 import API, ROOT, UI, auth, browser_options, database, ingest, post, server
from check_staff_governance import MEMBERS, PASSWORD, headers, login

MODEL_DIMENSIONS = 576
WINDOW = {"start": "2026-02-11T09:00:00Z", "end": "2026-02-11T11:00:00Z",
          "crop": {"left": 0, "top": 0, "right": 1, "bottom": 1}}


def jpeg(name):
    buffer = BytesIO()
    with Image.open(ROOT / "frontend/src/assets/demo" / f"{name}.webp") as photo:
        photo.convert("RGB").save(buffer, "JPEG")
    return buffer.getvalue()


def files(photo, window=WINDOW):
    return {"photo": ("reference.jpg", photo, "image/jpeg"), "search": (None, json.dumps(window))}


def complete_jobs(client):
    for _ in range(12):
        response = client.post("agent/appearance/claim", headers=auth("ingest"))
        response.raise_for_status()
        job = response.json()["job"]
        if job is None:
            return
        jpeg_data = b64decode(job["image"], validate=True)
        assert jpeg_data[:2] == b"\xff\xd8"
        if os.getenv("TRAXIS_FIXTURE_ONNX"):
            code = """
import sys
from pathlib import Path
from PIL import Image
from appearance_worker import AppearanceModel
from io import BytesIO
import json
vector = AppearanceModel(Path(sys.argv[1])).embed(Image.open(BytesIO(sys.stdin.buffer.read())))
print(json.dumps(vector))
"""
            model_run = subprocess.run(
                [os.environ["TRAXIS_MODEL_PYTHON"], "-c", code, os.environ["TRAXIS_FIXTURE_ONNX"]],
                input=jpeg_data, capture_output=True, cwd=ROOT / "laptop", check=True,
            )
            vector = json.loads(model_run.stdout.decode().splitlines()[-1])
        else:
            vector = [0.] * MODEL_DIMENSIONS
            vector[0 if job["kind"] == "reference" or jpeg_data == jpeg("north") else 1] = 1.
        endpoint = f"agent/appearance/{job['lease']}/complete"
        assert client.post(endpoint, headers=auth("case"), json={"embedding": vector}).status_code == 401
        post(client, endpoint, "ingest", {"embedding": vector})
        assert client.post(endpoint, headers=auth("ingest"), json={"embedding": vector}).status_code == 409
    raise AssertionError("The appearance queue did not drain.")


def test_api(client):
    case = login(client, "case@example.com")
    case.raise_for_status()
    member = headers(case.json())
    operator = login(client, "operator@example.com")
    operator.raise_for_status()
    assert client.get("search/image", headers=headers(operator.json())).status_code == 403
    assert client.get("search/image", headers=auth("case")).json()["enabled"] is False
    assert client.post("search/image", headers=member, files=files(b"not an image")).status_code == 422
    place = post(client, "locations", "admin", {"name": "Appearance fixture"})
    camera = post(client, "cameras", "admin", {
        "name": "Fictional north gate", "source_type": "mjpeg", "source_ref": "PHONE", "location_id": place["id"],
    })
    _, best = ingest(client, camera, 975, None, 0, captured_at="2026-02-11T10:00:00Z", read_status="unreadable",
                     images={"vehicle": ("evidence.jpg", jpeg("north"), "image/jpeg")})
    _, other = ingest(client, camera, 976, None, 0, captured_at="2026-02-11T10:02:00Z", read_status="unreadable",
                      images={"vehicle": ("evidence.jpg", jpeg("parking"), "image/jpeg")})
    created = client.post("search/image", headers=member, files=files(jpeg("north")))
    created.raise_for_status()
    path = f"search/image/{created.json()['id']}"
    another = login(client, "another@example.com")
    another.raise_for_status()
    assert client.get(path, headers=headers(another.json())).status_code == 404
    assert client.get(path, headers=member).json()["state"] == "pending"
    complete_jobs(client)
    result = client.get(path, headers=member)
    result.raise_for_status()
    assert result.json()["state"] == "ready"
    assert [item["sighting"]["id"] for item in result.json()["items"]] == [best, other]
    assert result.json()["items"][0]["sighting"]["read_status"] == "unreadable"
    case_id = post(client, "cases", "case", {
        "plate": "DEMO4231", "vehicle_description": "Fictional case", "reported_at": "2026-02-11T11:00:00Z",
        "last_known_location": "Fictional gate", "owner_contact": "fixture@example.test", "contact_verified": True,
    })["id"]
    matches = [client.post(f"{path}/candidate/{best}", headers=member, json={"case_id": case_id}) for _ in range(2)]
    assert all(reply.status_code == 200 for reply in matches), [reply.text for reply in matches]
    assert matches[0].json()["incident_id"] == matches[1].json()["incident_id"]
    from check_milestone3 import get
    info = get(client, f"cases/{case_id}", "case")
    assert info["timeline"] == [] and not info["notifications"]
    assert client.delete(path, headers=member).json()["state"] == "cancelled"
    return best


def test_ui(page, client, best):
    page.goto(UI)
    page.get_by_role("button", name="Staff sign-in").click()
    page.get_by_label("Staff email").fill("case@example.com")
    page.get_by_label("Password", exact=True).fill(PASSWORD)
    page.get_by_role("button", name="Sign in", exact=True).click()
    page.get_by_role("button", name="Plate search", exact=True).click()
    page.get_by_role("button", name="By photo", exact=True).click()
    page.get_by_label("Reference photograph").set_input_files({
        "name": "fictional.jpg", "mimeType": "image/jpeg", "buffer": jpeg("north"),
    })
    page.get_by_label("Search from", exact=True).fill("2026-02-11T09:00")
    page.get_by_label("Search until", exact=True).fill("2026-02-11T11:00")
    with page.expect_response(lambda reply: reply.url.endswith("/api/search/image") and reply.request.method == "POST") as result:
        page.get_by_role("button", name="Find similar vehicles", exact=True).click()
    assert result.value.status == 202, result.value.text()
    complete_jobs(client)
    identifier = result.value.json()["id"]
    detail = client.get(f"search/image/{identifier}", headers={
        "Authorization": result.value.request.header_value("authorization"),
    })
    assert detail.status_code == 200, detail.text
    assert detail.json()["state"] == "ready", detail.json()
    try:
        page.get_by_role("button", name=f"Compare #{best}", exact=True).click(timeout=6000)
    except Exception:
        print(page.get_by_role("region", name="Visual candidates").inner_text())
        raise
    expect(page.get_by_role("img", name="Vehicle evidence")).to_be_visible()


def main():
    backend = [sys.executable, str(ROOT / "scripts/check_staff_governance.py"), "--server"]
    frontend = ["node", "node_modules/vite/bin/vite.js", "--host", "127.0.0.1", "--port", "5174", "--strictPort"]
    with TemporaryDirectory(prefix="traxis-photo-") as evidence, database(evidence) as env:
        env.update(TRAXIS_AUTH_MODE="hybrid", TRAXIS_SUPABASE_PUBLISHABLE_KEY="fixture-key", TRAXIS_PHOTO_SEARCH="1")
        with psycopg.connect(env["DATABASE_URL"]) as db:
            for user, name, roles in MEMBERS.values():
                db.execute("INSERT INTO traxis.staff_members(user_id,display_name,roles) VALUES (%s,%s,%s)", (user, name, roles))
            db.execute("INSERT INTO traxis.staff_members(user_id,display_name,roles) VALUES (%s,%s,%s)",
                       ("00000000-0000-0000-0000-00000000000f", "Another case reviewer", ["view", "case"]))
        with server(backend, ROOT, env, API + "/api/health"), server(frontend, ROOT / "frontend", env, UI):
            with httpx.Client(base_url=API + "/api/", timeout=15) as client, sync_playwright() as playwright:
                best = test_api(client)
                browser = playwright.chromium.launch(**browser_options(), headless=True)
                page = browser.new_page(timezone_id="UTC")
                page.route("**/*", lambda route: route.continue_() if route.request.url.startswith((UI + "/", API + "/"))
                           else route.abort())
                test_ui(page, client, best)
                browser.close()
    print("Private appearance search, leases, unreadable candidates and named-staff comparison passed.")


if __name__ == "__main__":
    main()
