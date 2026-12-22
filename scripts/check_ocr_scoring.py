"""Run model-free scoring assertions with synthetic OCR only."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "laptop")]

from ocr_scoring import consensus, load_watchlist, score
from plate_read import Candidate, overlaps_another_vehicle, read_status
from traxis.observations import plate_key


def check_plate_reads():
    def observe(text, confidence, height=20):
        candidate = Candidate(0, .9)
        candidate.record_ocr(SimpleNamespace(text=text, confidence=confidence), (height, 80, 3))
        assert candidate.raw_ocr == (text or None)
        assert candidate.normalized == (plate_key(text) or "")
        return candidate

    # Averages over unused slots would have promoted this to 90%.
    padded = observe("TEST", [.75] * 4 + [1.] * 6)
    assert padded.ocr_confidence == .75 and not padded.reliable
    strong = observe("Te-st 01", [.9, .9, 0., .9, .9, 0., .9, .9, 0., 0.])
    assert strong.ocr_confidence == .9 and strong.reliable
    weak = observe("TEST01", [1.] * 5 + [.31])
    assert weak.ocr_confidence > .8 and not weak.reliable
    tiny = observe("TEST01", .99, height=11)
    assert not tiny.reliable and strong.rank() > tiny.rank()
    assert observe("TEST01", .8, height=12).reliable
    assert padded.rank() > observe("TES", .99).rank()
    assert strong.needs_lookalike_check and not tiny.needs_lookalike_check
    assert not observe("DEFT", .95).needs_lookalike_check
    assert strong.conflicts_with(observe("TESTOI", .96))
    assert observe("LABS", .92).conflicts_with(observe("LA85", .9))
    assert not strong.conflicts_with(observe("TEST01", .92))
    assert not strong.conflicts_with(observe("TESTOI", .6))
    assert not strong.conflicts_with(observe("REST01", .9))
    assert read_status(strong.normalized, strong.reliable, {"TEST01"}) == "readable"
    assert read_status(strong.normalized, strong.reliable, {"TEST01", "TESTOI"}) == "uncertain"
    assert read_status(tiny.normalized, tiny.reliable, {"TEST01"}) == "uncertain"
    assert read_status("", False, set()) == "unreadable"
    for invalid in [None, [], [.9] * 3, [1., 1., float("nan"), 1.], -1., 1.1]:
        result = observe("TEST", invalid)
        assert not result.reliable and result.ocr_confidence is None
    for text in ("", "T_EST", "TÉST1", "TE.ST1", "TE"):
        assert not observe(text, .99).reliable

    box = SimpleNamespace(x1=5, x2=25, y1=10, y2=30)
    vehicles = {1: (100.6, 40.9, 180, 95)}
    assert not overlaps_another_vehicle(box, 1, vehicles)
    vehicles[2] = (115, 60, 200, 150)
    assert overlaps_another_vehicle(box, 1, vehicles)
    vehicles[2] = (116, 60, 200, 150)
    assert not overlaps_another_vehicle(box, 1, vehicles)


def label(at, plate):
    return {"start_ms": at, "end_ms": at + 5, "lighting": "synthetic", "plate": plate}


def read(at, plate, classification):
    return {"start": at, "end": at + 3, "text": plate, "crop": True, "classification": classification}


def main():
    check_plate_reads()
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
