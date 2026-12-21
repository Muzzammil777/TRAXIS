"""Run local-only release gates in sequence. Requires disposable TLS PostgreSQL."""
import os
import subprocess
import sys

from check_milestone3 import ROOT, server

python = sys.executable


def run(*args, cwd=ROOT):
    subprocess.run([python, *args], cwd=cwd, check=True)


run("-m", "unittest", "discover", "-s", "tests", "-v", cwd=ROOT / "backend")
run("scripts/check_ocr_scoring.py")
preview = "http://127.0.0.1:4197"
os.environ["TRAXIS_TEST_UI"] = preview
with server(["node", "node_modules/vite/bin/vite.js", "preview", "--host", "127.0.0.1",
             "--port", "4197", "--strictPort"], ROOT / "frontend", os.environ.copy(), preview):
    run("frontend/check_motion.py")
    run("frontend/check_citizen_install.py")
    run("scripts/check_operations_recovery.py")
for name in ["citizen_locations", "traffic_trajectory", "milestone5", "staff_governance", "investigation_demo", "appearance", "camera_intelligence", "casework", "citizen_portal", "traffic_insights", "ingest_gate", "traffic_estimates", "evidence_redaction", "evaluation", "matching_advisories"]:
    args = ["--screenshots", os.environ["TRAXIS_SCREENSHOTS"]] if name == "traffic_trajectory" and os.getenv(
        "TRAXIS_SCREENSHOTS"
    ) else []
    if name == "staff_governance" and os.getenv("TRAXIS_TEST_RESTORE") == "1":
        args.append("--restore")
    run(f"scripts/check_{name}.py", *args)
