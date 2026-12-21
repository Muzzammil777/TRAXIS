"""Prove a stale disposable schema blocks ingest before evidence storage."""

from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import httpx

from check_milestone3 import ROOT, auth, database, jpeg, server

API = "http://127.0.0.1:8010"


def main():
    with TemporaryDirectory(prefix="traxis-ingest-gate-") as evidence, database(evidence) as env:
        env["TRAXIS_TEST_API_PORT"] = "8010"
        # The fixture owns its disposable database. Test an older complete schema.
        subprocess.run([sys.executable, "-m", "alembic", "downgrade", "0009_staff_and_holds"],
                       cwd=ROOT / "backend", env=env, check=True)
        before = sorted(Path(evidence).rglob("*.jpg"))
        script = [sys.executable, str(ROOT / "scripts/check_milestone3.py"), "--server"]
        with server(script, ROOT, env, API + "/api/health"), httpx.Client(base_url=API + "/api/") as client:
            ready = client.get("ready")
            assert ready.status_code == 503 and ready.json()["status"] == "schema_migration_required"
            response = client.post("sightings", headers=auth("ingest"), data={"metadata": "{}"},
                                   files={"vehicle": ("fictional.jpg", jpeg(), "image/jpeg")})
            assert response.status_code == 503 and "readiness" in response.json()["detail"]
            assert sorted(Path(evidence).rglob("*.jpg")) == before
    print("A schema older than 0010 blocks ingest before saving evidence.")


if __name__ == "__main__":
    main()
