"""Verify the two approved deployment versions and API readiness without staff credentials."""
import argparse
import re
import httpx

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--api", required=True)
parser.add_argument("--site", required=True)
parser.add_argument("--commit", required=True)
args = parser.parse_args()
if not re.fullmatch("[a-f0-9]{40}", args.commit):
    parser.error("Supply the complete approved Git commit.")
for url, path in [(args.api, "/api/ready"), (args.site, "/version.json")]:
    address = httpx.URL(url)
    if address.scheme != "https" and address.host not in ("127.0.0.1", "localhost"):
        parser.error("Use HTTPS for hosted services.")
    response = httpx.get(url.rstrip("/") + path, params={"release": args.commit}, timeout=75)
    result = response.json()
    print(path, response.status_code, result.get("status", ""), result.get("build"))
    if response.status_code != 200 or result.get("build") != args.commit or (
        path == "/api/ready" and result.get("status") != "ready"
    ):
        raise SystemExit("Release verification failed.")
