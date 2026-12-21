"""Convert an existing camera measurement to one aggregate report. Performs no network requests."""

import argparse
import json
from pathlib import Path


def summarize(window, source):
    cameras = window["cameras"]
    reconnect = window.get("reconnect_s")
    return {
        "format": "traxis-evaluation-v1", "source": source, "kind": "feeds",
        "cameras": len(cameras), "seconds": window["duration_s"],
        "processed": sum(row["processed"] for row in cameras), "dropped": sum(row["dropped"] for row in cameras),
        "reconnects": 1 if reconnect is not None else None,
        "p95_processing_ms": None,
        "maximum_reconnect_ms": round(reconnect * 1000, 2) if reconnect is not None else None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("measurement", type=Path)
    parser.add_argument("--source", choices=["synthetic", "held-out-replay", "physical-cameras"], required=True)
    parser.add_argument("--window", type=int, default=1, help="Number of the measurement window to summarize, starting at 1")
    args = parser.parse_args()
    try:
        windows = json.loads(args.measurement.read_text(encoding="utf-8-sig"))
        if not isinstance(windows, list):
            windows = [windows]
        if not 1 <= args.window <= len(windows):
            raise ValueError("Choose an existing measurement window.")
        window = windows[args.window - 1]
        if str(window.get("source_mode", "")).startswith("SIMULATION") and args.source != "synthetic":
            raise ValueError("Simulated camera runs must be labelled synthetic.")
        report = summarize(window, args.source)
    except (KeyError, TypeError, ValueError, OSError) as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
