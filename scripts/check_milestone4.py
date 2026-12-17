"""Exercise review and closure with isolated PostgreSQL and a mock Resend API."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

import httpx
from playwright.sync_api import expect, sync_playwright
from sqlalchemy import create_engine, make_url, update

from check_milestone3 import browser_options, API, ROOT, UI, auth, database, get, ingest, post, select_case, server, unlock_cases

sys.path.insert(0, str(ROOT / "backend"))
from traxis.db import EmailAttempt
from traxis.email_worker import RECONCILE_WINDOW, Resend, process_ready


class MockEmail:
    def __init__(self):
        self.calls = []
        self.accepted = {}
        self.events = {}
        self.failures = {"failure@example.com"}

    def request(self, request):
        assert request.url.host == "api.resend.com"
        assert request.headers["authorization"] == "Bearer fixture-provider"
        if request.method == "GET":
            identifier = request.url.path.rsplit("/", 1)[-1]
            return httpx.Response(200, json={"id": identifier, "last_event": self.events.get(identifier, "sent")})
        assert request.url.path == "/emails"
        payload = json.loads(request.content)
        key = request.headers["idempotency-key"]
        recipient = payload["to"][0]
        self.calls.append((key, recipient))
        assert "Observation time:" in payload["text"] and "+05:30 (Asia/Kolkata)" in payload["text"]
        assert "Control-room contact: desk@example.com" in payload["text"]
        assert "confirmed a vehicle sighting" in payload["text"] and "recovered" not in payload["text"]
        if recipient in self.failures:
            return httpx.Response(422, json={"message": "Fixture rejection"})
        if key in self.accepted:
            saved, prior_payload = self.accepted[key]
            assert payload == prior_payload
            return httpx.Response(200, json={"id": saved})
        identifier = f"fixture-{len(self.accepted) + 1}"
        self.accepted[key] = (identifier, payload)
        if recipient == "timeout@example.com":
            raise httpx.ReadTimeout("Fixture timed out after accepting", request=request)
        return httpx.Response(200, json={"id": identifier})


class Workflow:
    def __init__(self, client, engine):
        self.client = client
        self.engine = engine
        self.timestamp = datetime.now(timezone.utc).replace(microsecond=0)
        loc = post(client, "locations", "admin", {"name": "Email fixture camera", "latitude": 10.95, "longitude": 78.07})
        self.camera = post(client, "cameras", "admin", {"name": "Email fixture", "location_id": loc["id"],
                            "source_type": "mjpeg", "source_ref": "PHONE"})
        self.seed = 100

    def case(self, plate):
        result = post(self.client, "cases", "case", {"plate": plate, "vehicle_description": "Fictional hatchback",
            "reported_at": (self.timestamp - timedelta(hours=1)).isoformat(), "last_known_location": "Fixture location",
            "owner_contact": "+1 202 555 0100", "contact_verified": True})
        assert result["owner_email"] is None and result["email_verified_at"] is None
        return result["id"]

    def sighting(self, plate):
        self.seed += 1
        return ingest(self.client, self.camera, self.seed, plate, 1000, captured_at=self.timestamp.isoformat())[1]

    def incidents(self, sighting_id):
        rows = get(self.client, "incidents", "view")["items"]
        return [item for item in rows if item["sighting"]["id"] == sighting_id]

    def decision(self, incident_id, notify=False, status="confirmed"):
        return self.client.post(f"incidents/{incident_id}/decision", headers=auth("review"),
                                json={"status": status, "reason": "Fixture review", "notify_owner": notify})

    def detail(self, case_id):
        return get(self.client, f"cases/{case_id}", "case")

    def verify(self, case_id, email):
        post(self.client, f"cases/{case_id}/owner-email", "case", {"email": email})
        post(self.client, f"cases/{case_id}/owner-email/verify", "case", {"email": email, "verified": True})

    def notify(self, case, sighting):
        return post(self.client, f"cases/{case}/sightings/{sighting}/notify", "case", {})

    def latest(self, case):
        return self.detail(case)["notifications"][0]["attempts"][0]

    def advance(self, state, started=None):
        values = {"next_check_at": self.timestamp}
        if started:
            values["started_at"] = started
        with self.engine.begin() as connection:
            connection.execute(update(EmailAttempt).where(EmailAttempt.status == state,
                               EmailAttempt.next_check_at.is_not(None)).values(**values))

    def close(self, case):
        return post(self.client, f"cases/{case}/close", "case", {
            "verified_at": self.timestamp.isoformat(), "reason": "Fixture recovery verified separately by staff"})


def test_workflow(client, engine, provider, mock, browser):
    flow = Workflow(client, engine)
    phone = flow.case("M4PHONE")
    first = flow.sighting("M4PHONE")
    incident = flow.incidents(first)[0]
    rejected = flow.decision(incident["id"], notify=True)
    assert rejected.status_code == 409 and not flow.detail(phone)["timeline"]
    flow.decision(incident["id"]).raise_for_status()
    assert flow.detail(phone)["timeline"][0]["id"] == first
    assert flow.detail(phone)["notifications"] == []
    assert flow.detail(phone)["owner_contact"] == "+1 202 555 0100"
    process_ready(engine, provider)
    assert mock.calls == []

    page = browser.new_page(timezone_id="Asia/Kolkata")
    page.route("https://tiles.openfreemap.org/**", lambda route: route.abort())
    page.goto(UI)
    page.wait_for_load_state("networkidle")
    page.get_by_label("Evidence access token").fill("fixture-view")
    page.get_by_role("button", name="Unlock evidence").click()
    unlock_cases(page)
    select_case(page, phone)
    section = page.get_by_role("region", name="Owner email", exact=True)
    section.get_by_label("Email address").fill("owner@example.com")
    section.get_by_role("button", name="Save email").click()
    section.get_by_role("checkbox").check()
    section.get_by_role("button", name="Verify owner email").click()
    expect(section.get_by_text("Verified by", exact=False)).to_be_visible()
    timeline = page.get_by_role("region", name="Confirmed camera sightings")
    timeline.get_by_role("button", name="1. Email fixture", exact=False).click()
    timeline.get_by_role("button", name="Notify owner", exact=True).click()
    expect(page.get_by_role("region", name="Notification history").get_by_text(f"Sighting #{first} · Pending")).to_be_visible()
    first_request = flow.notify(phone, first)
    assert flow.notify(phone, first) == first_request

    combined = flow.case("M4COMBO")
    flow.verify(combined, "combined@example.com")
    combined_sighting = flow.sighting("M4COMBO")
    match = flow.incidents(combined_sighting)[0]
    assert match["verified_email_available"] and "combined@example.com" not in json.dumps(match)
    assert client.get(f"cases/{combined}", headers=auth("review")).status_code == 401
    assert client.post(f"cases/{combined}/owner-email", headers=auth("view"),
                       json={"email": "other@example.com"}).status_code == 401
    page.get_by_role("button", name="Operations", exact=True).click()
    panel = page.get_by_role("complementary", name="Incidents")
    panel.get_by_role("button", name="M4COMBO Email fixture", exact=False).click()
    page.get_by_label("Review access token").fill("fixture-review")
    page.get_by_role("button", name="Unlock", exact=True).click()
    panel.get_by_label("Decision reason").fill("Fixture review")
    with ThreadPoolExecutor(max_workers=4) as pool:
        with page.expect_response(lambda response: response.request.method == "POST"
                                  and response.url.endswith("/decision")) as decision:
            panel.get_by_role("button", name="Confirm sighting and notify owner").click()
            responses = [pool.submit(flow.decision, match["id"], True) for _ in range(4)]
        assert decision.value.ok
        assert all(response.result().is_success for response in responses)
    assert len(flow.detail(combined)["notifications"]) == 1
    assert len(flow.detail(combined)["notifications"][0]["attempts"]) == 1
    expect(panel.get_by_text("Owner notification requested.", exact=False)).to_be_visible()

    terminal = flow.case("M4FAILED")
    flow.verify(terminal, "failure@example.com")
    failing_sighting = flow.sighting("M4FAILED")
    flow.decision(flow.incidents(failing_sighting)[0]["id"], notify=True).raise_for_status()

    uncertain = flow.case("M4TIMEOUT")
    flow.verify(uncertain, "timeout@example.com")
    uncertain_sighting = flow.sighting("M4TIMEOUT")
    flow.decision(flow.incidents(uncertain_sighting)[0]["id"], notify=True).raise_for_status()

    stale_address = flow.case("M4ADDR")
    flow.verify(stale_address, "original@example.com")
    old_sighting = flow.sighting("M4ADDR")
    flow.decision(flow.incidents(old_sighting)[0]["id"], notify=True).raise_for_status()
    post(client, f"cases/{stale_address}/owner-email", "case", {"email": "updated@example.com"})
    assert not flow.detail(stale_address)["email_verified_at"] and flow.latest(stale_address)["status"] == "suppressed"
    assert client.post(f"cases/{stale_address}/owner-email/verify", headers=auth("case"),
                       json={"email":"original@example.com", "verified":True}).status_code == 409
    assert client.post(f"cases/{stale_address}/notifications/{flow.detail(stale_address)['notifications'][0]['id']}/retry",
                       headers=auth("case"), json={"attempt_id":flow.latest(stale_address)["id"]}).status_code == 409

    closed = flow.case("M4CLOSED")
    flow.verify(closed, "closed@example.com")
    closed_sighting = flow.sighting("M4CLOSED")
    flow.decision(flow.incidents(closed_sighting)[0]["id"], notify=True).raise_for_status()
    page.get_by_role("button", name="Cases", exact=True).click()
    select_case(page, closed)
    page.get_by_role("button", name="Record recovery and close case").click()
    recovery = page.get_by_role("region", name="Verified recovery")
    recovery.get_by_label("Recovery verified at").fill(
        flow.timestamp.astimezone(ZoneInfo("Asia/Kolkata")).strftime("%Y-%m-%dT%H:%M"))
    recovery.get_by_label("Recovery explanation").fill("Fixture recovery verified separately by staff")
    recovery.get_by_role("button", name="Confirm recovery and close").click()
    expect(recovery.get_by_text("Case closed by", exact=False)).to_be_visible()
    assert flow.latest(closed)["status"] == "suppressed"
    assert client.post(f"cases/{closed}/sightings/{closed_sighting}/notify", headers=auth("case"), json={}).status_code == 409
    post(client, "watchlist", "review", {"plate":"M4CLOSED","reason":"Independent operator flag",
         "active_from":(flow.timestamp - timedelta(hours=1)).isoformat(),
         "active_until":(flow.timestamp + timedelta(hours=1)).isoformat()})
    next_sighting = flow.sighting("M4CLOSED")
    only_flag, = flow.incidents(next_sighting)
    assert only_flag["category"] == "flagged"
    assert flow.decision(only_flag["id"], notify=True).status_code == 422
    flow.decision(only_flag["id"]).raise_for_status()

    discarded = flow.case("M4DISCARD")
    flow.verify(discarded, "discard@example.com")
    discarded_sighting = flow.sighting("M4DISCARD")
    match = flow.incidents(discarded_sighting)[0]
    flow.decision(match["id"], notify=False, status="dismissed").raise_for_status()
    assert client.post(f"cases/{discarded}/sightings/{discarded_sighting}/notify",
                       headers=auth("case"), json={}).status_code == 409

    process_ready(engine, provider)
    assert Counter(recipient for _, recipient in mock.calls) == Counter(
        ["owner@example.com", "combined@example.com", "failure@example.com", "timeout@example.com"])
    assert flow.latest(phone)["status"] == "submitted" and flow.latest(terminal)["status"] == "failed"
    assert flow.latest(uncertain)["status"] == "pending" and not flow.latest(uncertain)["provider_id"]
    failed = flow.detail(terminal)["notifications"][0]
    select_case(page, terminal)
    history = page.get_by_role("region", name="Notification history")
    expect(history.get_by_text(f"Sighting #{failing_sighting} · Failed")).to_be_visible()
    mock.failures.clear()
    with ThreadPoolExecutor(max_workers=4) as pool:
        retry_path = f"cases/{terminal}/notifications/{failed['id']}/retry"
        with page.expect_response(lambda response: response.request.method == "POST"
                                  and response.url.endswith(f"/{retry_path}")) as browser_retry:
            history.get_by_role("button", name="Retry failed email").click()
            requests = [pool.submit(post, client, retry_path, "case", {"attempt_id": failed["attempts"][0]["id"]})
                        for _ in range(4)]
        assert browser_retry.value.ok
        attempts = [response.result() for response in requests]
    assert len({item["attempt_id"] for item in attempts}) == 1
    expect(history.get_by_text(f"Sighting #{failing_sighting} · Pending")).to_be_visible()
    assert len(flow.detail(terminal)["notifications"][0]["attempts"]) == 2
    process_ready(engine, provider)
    assert flow.latest(terminal)["status"] == "submitted"
    assert flow.detail(closed)["timeline"][0]["id"] == closed_sighting
    return flow, phone, terminal, uncertain, closed


def main():
    mock = MockEmail()
    provider = Resend("fixture-provider", "TRAXIS <demo@example.com>", "desk@example.com",
                      ZoneInfo("Asia/Kolkata"), transport=httpx.MockTransport(mock.request))
    backend = [sys.executable, str(ROOT / "scripts/check_milestone3.py"), "--server"]
    frontend = ["node", "node_modules/vite/bin/vite.js", "--host", "127.0.0.1", "--port", "5174", "--strictPort"]
    with TemporaryDirectory(prefix="traxis-m4-") as evidence, database(evidence) as env:
        engine = create_engine(make_url(env["DATABASE_URL"]).set(drivername="postgresql+psycopg"), hide_parameters=True)
        with httpx.Client(base_url=API + "/api/", timeout=15) as client:
            with server(backend, ROOT, env, API + "/api/health"), server(frontend, ROOT / "frontend", env, UI):
                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch(**browser_options(), headless=True)
                    flow, phone, terminal, uncertain, closed = test_workflow(client, engine, provider, mock, browser)
                    browser.close()
            with server(backend, ROOT, env, API + "/api/health"):
                flow.advance("uncertain")
                process_ready(engine, provider)
                assert flow.latest(uncertain)["status"] == "submitted"
                assert len({key for key, recipient in mock.calls if recipient == "timeout@example.com"}) == 1
                assert Counter(recipient for _, recipient in mock.calls) == Counter(
                    ["owner@example.com", "combined@example.com", "failure@example.com", "failure@example.com",
                     "timeout@example.com", "timeout@example.com"])
                assert len(mock.accepted) == 4
                mock.events[flow.latest(phone)["provider_id"]] = "delivered"
                flow.advance("submitted")
                process_ready(engine, provider)
                assert flow.latest(phone)["status"] == "delivered" and flow.latest(phone)["delivered_at"]
                assert flow.latest(terminal)["status"] == "submitted" and not flow.latest(terminal)["delivered_at"]
                assert flow.detail(closed)["closed_at"] and flow.latest(closed)["status"] == "suppressed"
                assert flow.detail(closed)["recovery_reason"] == "Fixture recovery verified separately by staff"
                assert [item["status"] for item in flow.detail(terminal)["notifications"][0]["attempts"]] == ["submitted","failed"]
                assert flow.detail(2)["owner_email"] is None

                late_case = flow.case("M4LATE")
                flow.verify(late_case, "timeout@example.com")
                late_sighting = flow.sighting("M4LATE")
                flow.decision(flow.incidents(late_sighting)[0]["id"], notify=True).raise_for_status()
                process_ready(engine, provider)
                before = len(mock.calls)
                flow.advance("uncertain", flow.timestamp - RECONCILE_WINDOW - timedelta(minutes=1))
                process_ready(engine, provider)
                assert len(mock.calls) == before and "Check the provider dashboard" in flow.latest(late_case)["detail"]
        engine.dispose()
    provider.client.close()
    print("Milestone 4 UI, queue, concurrent retries, delivery, timeout safety and closure passed with a mock provider.")


if __name__ == "__main__":
    main()
