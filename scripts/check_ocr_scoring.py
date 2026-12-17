"""Run model-free scoring assertions with synthetic OCR only."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "laptop")]

from ocr_scoring import consensus, load_watchlist, score


def label(at, plate):
    return {"start_ms": at, "end_ms": at + 5, "lighting": "synthetic", "plate": plate}


def read(at, plate, classification):
    return {"start": at, "end": at + 3, "text": plate, "crop": True, "classification": classification}


def main():
    sample = dict(text="TEST01", crop=True, visible=.85, sharpness=25, area=80, confidence=.7, context=.25)
    conflict = dict(sample, text="TESTOI", confidence=.99)
    assert consensus([sample, conflict, sample]) == sample
    assert consensus([sample, conflict]) == conflict
    rows, _, _ = score([label(0, "TEST01")], [read(0, "TESTOI", "uncertain")])
    assert rows[0]["lookalike_only"] and rows[0]["result"] == "wrong_plate"
    with TemporaryDirectory() as work:
        file = Path(work) / "watchlist.json"
        file.write_text('["DEMO-1234", "DEMO1234"]', encoding="utf-8")
        watchlist = load_watchlist(file)
        assert watchlist == {"DEMO1234"}
        file.write_text('["!"]', encoding="utf-8")
        try:
            load_watchlist(file)
        except ValueError:
            pass
        else:
            raise AssertionError("Invalid plate accepted")

    labels = [label(0, "DEMO1234"), label(10, "DEMO5678"), label(20, None),
              label(30, "DEMO5678"), label(40, "DEMO5678")]
    detections = [read(0, "Demo 1234", "readable"), read(10, "DEMO1234", "uncertain"),
                  read(20, "DEMO1234", "readable"), read(30, "DEMO1234", "unreadable"),
                  read(50, "DEMO1234", "readable")]
    results, extras, counts = score(labels, detections, watchlist)
    assert extras == 1
    assert counts == {"correct": 1, "false": 1, "unverifiable_label": 1, "unlabelled_detection": 1}
    assert [row["offline_watchlist_candidate"] for row in results] == [
        "correct", "false", "unverifiable_label", None, None,
    ]
    assert results[0]["result"] == "exact_full_plate"
    assert results[4]["result"] == "missed_passage"
    assert "DEMO" not in str(results)
    default, _, _ = score(labels, detections)
    assert all("offline_watchlist_candidate" not in row for row in default)
    print("PASS: held-out accuracy categories and private watchlist candidate counts")


if __name__ == "__main__":
    main()
