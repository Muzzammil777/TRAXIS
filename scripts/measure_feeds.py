"""Measure camera telemetry over a fixed interval without changing camera settings."""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from statistics import mean
from time import monotonic, sleep

from dotenv import load_dotenv
import httpx


def measure(client, headers, camera_ids, seconds):
    data = {key: {"camera_id": key, "processed": 0, "dropped": 0, "delay_total": 0.0,
                  "statuses": {}, "ages": [], "last": None, "last_status": None,
                  "non_running_since": None, "longest_non_running_s": 0.0} for key in camera_ids}
    errors = 0
    start_at = datetime.now(timezone.utc).isoformat()
    started = monotonic()
    while True:
        elapsed = monotonic() - started
        try:
            response = client.get("operations", headers=headers)
            response.raise_for_status()
            rows = {row["id"]: row for row in response.json()}
        except httpx.HTTPError as failure:
            if isinstance(failure, httpx.HTTPStatusError) and failure.response.status_code < 500:
                raise
            errors += 1
            rows = {}
        for key, summary in data.items():
            row = rows.get(key)
            status = row["status"] if row else "not_reported"
            summary["statuses"][status] = summary["statuses"].get(status, 0) + 1
            summary["last_status"] = status
            if summary["non_running_since"] is None and status != "running":
                summary["non_running_since"] = elapsed
            if summary["non_running_since"] is not None:
                summary["longest_non_running_s"] = max(summary["longest_non_running_s"],
                                                        elapsed - summary["non_running_since"])
                if status == "running":
                    summary["non_running_since"] = None
            if not row:
                continue
            summary.update(name=row["name"], source_type=row["source_type"], target_hz=row["sample_hz"])
            if row.get("frame_age_ms") is not None and status == "running":
                summary["ages"].append(row["frame_age_ms"])
            if not row.get("run_id"):
                continue
            previous = summary["last"]
            summary["last"] = row
            if previous is None:
                continue
            same_run = row["run_id"] == previous["run_id"]
            before = previous["processed"] if same_run else 0
            summary["processed"] += max(0, row["processed"] - before)
            summary["dropped"] += max(0, row["dropped"] - (previous["dropped"] if same_run else 0))
            summary["delay_total"] += (row["processed"] * (row["mean_delay_ms"] or 0)
                                       - before * (previous["mean_delay_ms"] or 0))
        if elapsed >= seconds:
            break
        sleep(min(1, max(0, seconds - (monotonic() - started))))
    report = []
    for summary in data.values():
        ages = summary.pop("ages")
        total_delay = summary.pop("delay_total")
        summary.pop("last")
        summary.pop("non_running_since")
        summary["longest_non_running_s"] = round(summary["longest_non_running_s"], 2)
        report.append(dict(summary, achieved_hz=round(summary["processed"] / elapsed, 3),
                           mean_queue_delay_ms=round(max(0, total_delay) / summary["processed"], 1)
                           if summary["processed"] else None,
                           mean_preview_frame_age_ms=round(mean(ages), 1) if ages else None))
    continuous = errors == 0 and all(
        camera["processed"] > 0 and set(camera["statuses"]) == {"running"} for camera in report
    )
    return {"started_at": start_at, "duration_s": round(elapsed, 2), "api_poll_errors": errors,
            "continuous": continuous, "cameras": report}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("--camera-id", type=int, action="append", required=True)
    parser.add_argument("--seconds", type=int, default=1800)
    parser.add_argument("--require-continuous", action="store_true",
                        help="Exit with status 1 if a feed stops running or processing, or API polling fails")
    args = parser.parse_args()
    if args.seconds < 1 or len(set(args.camera_id)) != len(args.camera_id):
        parser.error("Use a positive duration and distinct camera IDs.")
    url = httpx.URL(args.api)
    if url.scheme != "https" and not (url.scheme == "http" and url.host in {"127.0.0.1", "localhost", "::1"}):
        parser.error("Use HTTPS for a remote API.")
    if url.host in {"127.0.0.1", "localhost", "::1"}:
        load_dotenv(Path(__file__).resolve().parents[1] / "backend" / ".env")
    token = os.getenv("TRAXIS_VIEW_TOKEN")
    if not token:
        parser.error("Set TRAXIS_VIEW_TOKEN.")
    with httpx.Client(base_url=args.api.rstrip("/") + "/api/", timeout=4) as client:
        report = measure(client, {"Authorization": f"Bearer {token}"}, args.camera_id, args.seconds)
    print(json.dumps(report, indent=2))
    if args.require_continuous and not report["continuous"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
