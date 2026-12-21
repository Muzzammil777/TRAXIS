"""Rehearse staff roles, retention and backup with fictional data on loopback."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import UUID

import httpx
from playwright.sync_api import expect, sync_playwright
import psycopg
from psycopg import sql

from check_milestone3 import API, LOCAL_POSTGRES, ROOT, UI, auth, browser_options, database, jpeg, run_server, server

MEMBERS = {
    "operator@example.com": (UUID(int=11), "Fixture Operator", ["view"]),
    "admin@example.com": (UUID(int=12), "Fixture Administrator", ["view", "admin"]),
    "review@example.com": (UUID(int=13), "Fixture Reviewer", ["view", "review"]),
    "case@example.com": (UUID(int=14), "Fixture Case Staff", ["view", "case"]),
}
PASSWORD = "fixture-password"


def fixture_server():
    sys.path.insert(0, str(ROOT / "backend"))
    from unittest.mock import patch
    from traxis import staff

    def identity(url, **kwargs):
        assert url == "https://fixture.invalid/auth/v1/token"
        assert kwargs["headers"] == {"apikey": "fixture-key"}
        assert kwargs["params"] == {"grant_type": "password"}
        login = kwargs["json"]
        record = MEMBERS.get(login["email"], (UUID(int=15),))
        request = httpx.Request("POST", url)
        if login["password"] != PASSWORD:
            return httpx.Response(400, request=request)
        return httpx.Response(200, request=request, json={
            "expires_in": 3600, "user": {"id": str(record[0]), "user_metadata": {"roles": ["admin"]}},
        })

    with patch.object(staff.httpx, "post", identity):
        run_server()


def login(client, email, password=PASSWORD):
    return client.post("staff/login", json={"email": email, "password": password})


def headers(account):
    return {"Authorization": "Bearer " + account["token"]}


def api_check(client, connection, sighting):
    assert client.get("sightings", headers=auth("view")).status_code == 401
    assert client.get("agent/cameras", headers=auth("ingest")).status_code == 200
    assert client.get("ready").json()["status"] == "ready"
    with httpx.Client(base_url=API + "/api/", transport=httpx.HTTPTransport(local_address="127.0.0.2")) as rejected:
        assert login(rejected, "uninvited@example.com").status_code == 401
        assert login(rejected, "operator@example.com", "wrong").status_code == 401
    accounts = {}
    for email, (_, name, roles) in MEMBERS.items():
        response = login(client, email)
        response.raise_for_status()
        account = response.json()
        assert account["name"] == name and account["roles"] == roles
        accounts[roles[-1]] = account
        assert client.get("sightings", headers=headers(account)).status_code == 200
        assert client.get("agent/cameras", headers=headers(account)).status_code == 401
        for endpoint, required in (("cases", "case"), ("review/access", "review"), ("admin/retention", "admin")):
            assert client.get(endpoint, headers=headers(account)).status_code == (200 if required in roles else 403)
    admin = headers(accounts["admin"])
    operator = headers(accounts["view"])
    evidence = f"sightings/{sighting}/evidence/vehicle"
    assert client.get(evidence, headers=operator).content == jpeg()
    before = client.get("admin/retention", headers=admin).json()
    assert before["candidates"] == 1 and before["protected"] == 0
    assert client.post(f"admin/holds/{sighting}", headers=operator, json={"active": True}).status_code == 403
    for active in (True, True, False, True):
        response = client.post(f"admin/holds/{sighting}", headers=admin, json={"active": active})
        response.raise_for_status()
        preview = client.get("admin/retention", headers=admin).json()
        assert preview["holds"] == ([sighting] if active else [])
        assert preview["candidates"] == int(not active) and preview["protected"] == int(active)
    events = client.get("admin/audit", headers=admin).json()
    assert any(row["action"].endswith("/evidence/{kind}") and row["http_status"] == 200
               and row["resource_id"] == sighting for row in events)
    assert "fixture-password" not in str(events) and "trs_" not in str(events)
    assert client.post("staff/logout", headers=operator).status_code == 204
    assert client.get("sightings", headers=operator).status_code == 401
    connection.execute("UPDATE traxis.staff_members SET enabled=false WHERE user_id=%s",
                       (MEMBERS["review@example.com"][0],))
    assert client.get("sightings", headers=headers(accounts["review"])).status_code == 401
    print("Staff permission isolation, audit, holds, revocation and logout passed.")


def browser_check(sighting):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(**browser_options(), headless=True)
        page = browser.new_page(viewport={"width": 820, "height": 900}, service_workers="block")
        page.route("**/*", lambda route: route.continue_() if route.request.url.startswith((UI + "/", API + "/"))
                   else route.abort())
        page.goto(UI)
        page.get_by_role("button", name="Staff sign-in").click()
        page.get_by_label("Staff email").fill("admin@example.com")
        page.get_by_label("Password", exact=True).fill(PASSWORD)
        page.get_by_role("button", name="Sign in", exact=True).click()
        page.get_by_role("button", name="Settings", exact=True).click()
        page.get_by_text("Evidence retention and access log", exact=True).click()
        page.get_by_role("button", name="Refresh retention preview and access log").click()
        expect(page.get_by_text(f"Active holds #{sighting}")).to_be_visible()
        page.get_by_label("Sighting ID").fill(str(sighting))
        page.get_by_label("Hold action").select_option("release")
        page.get_by_role("button", name="Save hold").click()
        expect(page.get_by_text("Evidence hold released.")).to_be_visible()
        expect(page.get_by_text("Active holds · None")).to_be_visible()
        page.get_by_role("button", name="Cases", exact=True).click()
        expect(page.get_by_text("Your staff account lacks this permission.")).to_be_visible()
        if os.getenv("TRAXIS_SCREENSHOTS"):
            page.get_by_role("button", name="Settings", exact=True).click()
            page.get_by_text("Evidence retention and access log", exact=True).click()
            page.get_by_role("button", name="Refresh retention preview and access log").click()
            expect(page.get_by_role("region", name="Access log")).to_be_visible()
            page.screenshot(path=Path(os.environ["TRAXIS_SCREENSHOTS"]) / "staff-governance.png", full_page=True)
        page.get_by_role("button", name="Sign out", exact=True).click()
        expect(page.get_by_label("Staff email")).to_be_visible()
        browser.close()
    print("Staff sign-in and hold management passed in Chromium at tablet width.")


def restore_check(source_url, evidence):
    target = "traxis_restore_" + UUID(bytes=os.urandom(16)).hex[:10]
    with TemporaryDirectory(prefix="traxis-backup-") as folder, psycopg.connect(
        "dbname=postgres " + LOCAL_POSTGRES, autocommit=True
    ) as control:
        backup = Path(folder) / "traxis.dump"
        subprocess.run(["pg_dump", "--format=custom", "--no-owner", "--schema=traxis",
                        "--schema=public", "--exclude-table-data=traxis.staff_sessions",
                        "--file", str(backup), source_url], check=True)
        objects = Path(folder) / "evidence"
        shutil.copytree(evidence, objects)
        control.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(target)))
        try:
            target_url = psycopg.conninfo.make_conninfo(LOCAL_POSTGRES, dbname=target)
            subprocess.run(["pg_restore", "--exit-on-error", "--single-transaction", "--clean", "--if-exists", "--no-owner",
                            "--dbname", target_url, str(backup)], check=True)
            with psycopg.connect(target_url) as restored:
                assert restored.execute("SELECT version_num FROM alembic_version").fetchone()[0] == "0012_camera_intelligence"
                assert restored.execute("SELECT count(*) FROM traxis.staff_sessions").fetchone()[0] == 0
                assert restored.execute("SELECT count(*) FROM traxis.evidence_holds").fetchone()[0] == 2
                for path, in restored.execute("SELECT vehicle_path FROM traxis.sightings"):
                    assert sha256((objects / path).read_bytes()).digest() == sha256((Path(evidence)/path).read_bytes()).digest()
        finally:
            control.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(target)))
    print("pg_dump and pg_restore passed with schema revision, hold history and private evidence checksums.")


def main(run_restore):
    with TemporaryDirectory(prefix="traxis-staff-") as evidence, database(evidence) as env:
        env.update(TRAXIS_AUTH_MODE="staff", TRAXIS_SUPABASE_PUBLISHABLE_KEY="fixture-key", TRAXIS_RETENTION_DAYS="30")
        with psycopg.connect(env["DATABASE_URL"], autocommit=True) as connection:
            for user, name, roles in MEMBERS.values():
                connection.execute("INSERT INTO traxis.staff_members(user_id, display_name, roles) VALUES (%s,%s,%s)",
                                   (user, name, roles))
            sighting = connection.execute(
                "UPDATE traxis.sightings SET created_at=now()-interval '40 days' RETURNING id"
            ).fetchone()[0]
            with server([sys.executable, __file__, "--server"], ROOT, env, API + "/api/health"), server(
                ["node", "node_modules/vite/bin/vite.js", "--host", "127.0.0.1", "--port", "5174", "--strictPort"],
                ROOT / "frontend", env, UI,
            ), httpx.Client(base_url=API + "/api/", timeout=10) as client:
                api_check(client, connection, sighting)
                browser_check(sighting)
            if run_restore:
                restore_check(env["DATABASE_URL"], evidence)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", action="store_true")
    parser.add_argument("--restore", action="store_true")
    args = parser.parse_args()
    fixture_server() if args.server else main(args.restore)
