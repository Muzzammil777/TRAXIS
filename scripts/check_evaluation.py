"""Check that only aggregate evaluations reach the admin workspace."""
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
from playwright.sync_api import expect, sync_playwright

from check_milestone3 import ROOT, auth, browser_options, database, get, post, server

API = "http://127.0.0.1:8013"
UI = "http://127.0.0.1:5183"

FIXTURE = {"format": "traxis-evaluation-v1", "kind": "appearance", "source": "synthetic",
           "model": "mobilenet-v3-small-imagenet-v1", "gallery_size": 3, "positive_queries": 2,
           "negative_queries": 1, "top1": 1, "top5": 2, "top10": 2,
           "false_accepts": 0, "threshold": .8, "median_embedding_ms": 8.1}


def exercise(client, page):
    fixture = json.loads(Path(os.environ["TRAXIS_SYNTHETIC_EVALUATION"]).read_text(encoding="utf-8")) if os.getenv(
        "TRAXIS_SYNTHETIC_EVALUATION") else FIXTURE
    assert fixture["source"] == "synthetic"
    path = "evaluation-reports"
    assert client.get(path, headers=auth("view")).status_code == 401
    assert client.post(path, headers=auth("case"), json=fixture).status_code == 401
    rejected = client.post(path, headers=auth("admin"), json={**fixture, "plate": "FIXTUREPRIVATE"})
    assert rejected.status_code == 422 and "FIXTUREPRIVATE" not in rejected.text
    assert client.post(path, headers=auth("admin"), json={**fixture, "top5": 999}).status_code == 422
    assert client.post(path, headers=auth("admin"), content=b"x" * 4097).status_code == 413
    assert post(client, path, "admin", fixture) == post(client, path, "admin", fixture)
    assert len(get(client, path, "admin")) == 1
    page.goto(UI)
    page.get_by_label("Evidence access token").fill("fixture-view")
    page.get_by_role("button", name="Unlock evidence").click()
    page.get_by_role("button", name="Settings", exact=True).click()
    page.get_by_label("Administrator access token").fill("fixture-admin")
    page.get_by_role("button", name="Unlock", exact=True).click()
    page.get_by_text("Performance evaluations", exact=True).click()
    expect(page.get_by_role("heading", name="Appearance retrieval")).to_be_visible()
    expect(page.get_by_text("Recall@1", exact=True)).to_be_visible()
    page.get_by_label("Evaluation source").select_option("physical-cameras")
    expect(page.get_by_text("No evaluations for the selected source.")).to_be_visible()
    sample = {
        "format": "traxis-evaluation-v1", "kind": "ocr", "source": "synthetic",
        "readable": 4, "exact": 3, "missed": 1, "total": 5, "false_candidates": None,
    }
    page.get_by_label("Aggregate evaluation report").set_input_files({
        "name": "fictional-ocr.json", "mimeType": "application/json", "buffer": json.dumps(sample).encode()
    })
    page.get_by_role("button", name="Import evaluation").click()
    expect(page.get_by_text("Evaluation registered.")).to_be_visible()
    page.get_by_label("Evaluation source").select_option("synthetic")
    expect(page.get_by_role("heading", name="Plate OCR", exact=True)).to_be_visible()
    feed_fixture = os.getenv("TRAXIS_SYNTHETIC_FEED_EVALUATION")
    feed = json.loads(Path(feed_fixture).read_text(encoding="utf-8")) if feed_fixture else {
        "format": "traxis-evaluation-v1", "kind": "feeds", "source": "synthetic",
        "cameras": 4, "seconds": 20.0, "processed": 70, "dropped": 9, "reconnects": 1,
        "p95_processing_ms": None, "maximum_reconnect_ms": 1450.0,
    }
    assert feed["source"] == "synthetic"
    post(client, path, "admin", feed)
    assert len(get(client, path, "admin")) == 3
    page.get_by_text("Performance evaluations", exact=True).click()
    page.get_by_text("Performance evaluations", exact=True).click()
    expect(page.get_by_role("heading", name="Camera processing", exact=True)).to_be_visible()


def main():
    backend = [sys.executable, str(ROOT / "scripts/check_milestone3.py"), "--server"]
    frontend = ["node", "node_modules/vite/bin/vite.js", "--host", "127.0.0.1", "--port", "5183", "--strictPort"]
    with TemporaryDirectory(prefix="traxis-evaluation-") as evidence, database(evidence) as env:
        env.update(VITE_API_URL=API, TRAXIS_FRONTEND_ORIGIN=UI, TRAXIS_TEST_API_PORT="8013")
        with server(backend, ROOT, env, API + "/api/health"), server(frontend, ROOT / "frontend", env, UI):
            with httpx.Client(base_url=API + "/api/", timeout=15) as client, sync_playwright() as playwright:
                browser = playwright.chromium.launch(**browser_options(), headless=True)
                page = browser.new_page()
                page.route("**/*", lambda route: route.continue_() if route.request.url.startswith((UI + "/", API + "/"))
                           else route.abort())
                exercise(client, page)
                browser.close()
    print("Aggregate-only evaluation submission, deduplication, permission, source filters and report display passed.")


if __name__ == "__main__":
    main()
