"""Verify contact-gated reporter status, isolation, and update handling."""

import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

import httpx
from playwright.sync_api import expect, sync_playwright

from check_milestone3 import ROOT, auth, browser_options, get, jpeg, post, database, run_server, server

API = "http://127.0.0.1:8007"
UI = "http://127.0.0.1:5177"


def fixture_server():
    sys.path.insert(0, str(ROOT / "backend"))
    from traxis import api
    from traxis.email_worker import ProviderResult

    class Provider:
        sender = "fixture@example.com"
        client = httpx.Client()

        def send(self, key, payload, reconciling):
            assert payload["to"] == ["fixture@example.com"]
            Path(os.environ["TRAXIS_TEST_MAIL"]).write_text(payload["text"], encoding="utf-8")
            return ProviderResult("submitted", "Fictional delivery", "fixture-email")

    api.configured_provider = Provider
    run_server()


def setup_reports(client):
    receipts = [str(uuid4()), str(uuid4())]
    for receipt, plate in zip(receipts, ("PORTALFIX1", "PORTALFIX2")):
        reply = client.post("citizen-reports", json={
            "receipt": receipt, "plate": plate, "vehicle_description": "Fictional vehicle",
            "last_seen_at": "2026-02-11T10:00:00Z", "last_known_location": "Fictional location",
            "owner_contact": "fixture@example.com",
        })
        reply.raise_for_status()
    rows = client.get("citizen-reports", headers=auth("case")).json()["items"]
    return receipts, {row["receipt"]: row["id"] for row in rows}


def check_api(client, receipts, ids, mailbox):
    assert client.get("citizen/status", params={"receipt": receipts[0]}).status_code == 401
    assert client.post(f"citizen/reports/{ids[receipts[0]]}/access-code", headers=auth("view"),
                       json={"contact_verified": True}).status_code == 401
    reply = client.post("citizen/verification/email", json={"receipt": receipts[0], "email": "wrong@example.com"})
    assert reply.status_code == 202 and not mailbox.exists()
    reply = client.post("citizen/verification/email", json={"receipt": receipts[0], "email": "fixture@example.com"})
    assert reply.status_code == 202
    code = mailbox.read_text().split("code is ")[1].split(".")[0]
    invalid = client.post("citizen/verification/confirm", json={"receipt": receipts[1], "code": code})
    assert invalid.status_code == 401
    grant = client.post("citizen/verification/confirm", json={"receipt": receipts[0], "code": code})
    grant.raise_for_status()
    assert client.post("citizen/verification/confirm", json={"receipt": receipts[0], "code": code}).status_code == 401
    permission = {"Authorization": "Bearer " + grant.json()["token"]}
    client.post("citizen/updates", headers=permission, json={
        "kind": "more_information", "note": "Fictional extra details.",
    }).raise_for_status()
    detail = client.get("citizen/status", headers=permission, params={"receipt": receipts[1]}).json()
    assert detail["receipt"] == receipts[0] and detail["phase"] == "received"
    assert set(detail) == {"receipt", "submitted_at", "phase", "updates"}
    files = {"image": ("fictional.jpg", jpeg(), "image/jpeg")}
    data = {"kind": "document_scan"}
    assert client.post("citizen/attachments", data=data, files=files).status_code == 401
    assert client.post("citizen/attachments", headers=permission, data=data,
                       files={"image": ("bad.jpg", b"invalid", "image/jpeg")}).status_code == 422
    for _ in range(2):
        assert client.post("citizen/attachments", headers=permission, data=data, files=files).status_code == 201
    assets = get(client, f"citizen/reports/{ids[receipts[0]]}/attachments", "case")
    assert len(assets) == 1 and assets[0]["kind"] == "document_scan"
    image = f"citizen/attachments/{assets[0]['id']}/evidence"
    assert client.get(image, headers=permission).status_code == 401
    assert client.get(image, headers=auth("view")).status_code == 401
    evidence = client.get(image, headers=auth("case"))
    assert evidence.headers["cache-control"] == "private, no-store" and evidence.content.startswith(b"\xff\xd8")
    assert not get(client, f"citizen/reports/{ids[receipts[1]]}/attachments", "case")
    case = post(client, f"citizen-reports/{ids[receipts[0]]}/open-case", "case", {"contact_verified": True})
    updates = get(client, f"citizen/cases/{case['case_id']}/updates", "case")
    assert len(updates) == 1 and updates[0]["note"] == "Fictional extra details."
    assert client.get("citizen/status", headers=permission).json()["phase"] == "case_open"
    client.delete("citizen/status", headers=permission).raise_for_status()
    assert client.get("citizen/status", headers=permission).status_code == 401


def check_ui(page, client, receipt, identifier):
    code = post(client, f"citizen/reports/{identifier}/access-code", "case", {"contact_verified": True})["code"]
    page.goto(UI + "/report.html")
    page.get_by_role("button", name="Track a report", exact=True).click()
    page.get_by_label("Report reference").fill(receipt)
    page.get_by_label("Verification code").fill(code)
    page.get_by_role("button", name="Verify and view progress").click()
    expect(page.get_by_text("Report received", exact=True)).to_be_visible()
    page.get_by_label("Update type").select_option("recovery_requested")
    page.get_by_label("Details for case staff").fill("Fictional recovery request.")
    page.get_by_role("button", name="Send an update").click()
    expect(page.get_by_role("status").filter(has_text="Your update was received.")).to_be_visible()
    page.get_by_label("Choose attachment image").set_input_files({
        "name": "fictional.jpg", "mimeType": "image/jpeg", "buffer": jpeg(),
    })
    page.get_by_role("button", name="Upload attachment").click()
    expect(page.get_by_text("Attachment received.", exact=True)).to_be_visible()
    page.get_by_label("Language", exact=True).select_option("ta")
    expect(page.get_by_text("புகார் பெறப்பட்டது", exact=True)).to_be_visible()
    updates = get(client, f"citizen/reports/{identifier}/updates", "case")
    assert updates[0]["kind"] == "recovery_requested"
    assert len(get(client, f"citizen/reports/{identifier}/attachments", "case")) == 1


def main():
    if "--server" in sys.argv:
        fixture_server()
        return
    backend = [sys.executable, __file__, "--server"]
    frontend = ["node", "node_modules/vite/bin/vite.js", "--host", "127.0.0.1", "--port", "5177", "--strictPort"]
    with TemporaryDirectory(prefix="traxis-citizen-portal-") as evidence, database(evidence) as env:
        mailbox = Path(evidence) / "fixture-code.txt"
        env.update(VITE_API_URL=API, TRAXIS_FRONTEND_ORIGIN=UI, TRAXIS_TEST_API_PORT="8007",
                   TRAXIS_TEST_MAIL=str(mailbox), TRAXIS_CITIZEN_CODE_SECRET="synthetic fixture pepper for local tests only")
        with server(backend, ROOT, env, API + "/api/health"), server(frontend, ROOT / "frontend", env, UI):
            with httpx.Client(base_url=API + "/api/", timeout=15) as client, sync_playwright() as playwright:
                receipts, ids = setup_reports(client)
                check_api(client, receipts, ids, mailbox)
                browser = playwright.chromium.launch(**browser_options(), headless=True)
                page = browser.new_page(viewport={"width": 390, "height": 844})
                page.route("**/*", lambda route: route.continue_() if route.request.url.startswith((UI + "/", API + "/"))
                           else route.abort())
                check_ui(page, client, receipts[1], ids[receipts[1]])
                browser.close()
    print("Citizen session isolation, one-time email and staff codes, recovery request, and Tamil view passed.")


if __name__ == "__main__":
    main()
