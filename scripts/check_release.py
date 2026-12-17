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
    run("scripts/check_operations_recovery.py")
for name in ["citizen_locations", "traffic_trajectory", "milestone5"]:
    run(f"scripts/check_{name}.py")
