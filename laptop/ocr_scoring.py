"""Score held-out replay observations without importing the vision models."""

from collections import Counter, defaultdict
import json

from traxis.observations import plate_key


def consensus(samples):
    """Compare real candidates. Never manufacture a new plate from similar characters."""
    votes = Counter(row["text"] for row in samples if row["text"])
    return max(samples, key=lambda row: (
        votes[row["text"]], row["crop"], row["visible"], row["sharpness"],
        row["area"], row["confidence"], row["context"],
    ))


def breakdown(rows):
    by_light = defaultdict(Counter)
    for row in rows:
        by_light[row["lighting"]][row["result"]] += 1
    return dict(by_light)


def candidate_key(found):
    if found and found["classification"] in {"readable", "uncertain"}:
        return plate_key(found["text"])
    return None


def load_watchlist(path):
    try:
        entries = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        raise ValueError("Provide a readable JSON watchlist file.") from None
    if not isinstance(entries, list) or not entries or not all(
        isinstance(entry, str) and plate_key(entry) for entry in entries
    ):
        raise ValueError("Watchlist must be a nonempty JSON list of valid plate strings.")
    return {plate_key(entry) for entry in entries}


def score(labels, detections, watchlist=None):
    # Pair by observed time only. OCR text plays no role in choosing a detection.
    unused = set(range(len(detections)))
    outcomes = []
    candidates = Counter(correct=0, false=0, unverifiable_label=0, unlabelled_detection=0)
    for label in labels:
        ranked = []
        for index in unused:
            found = detections[index]
            overlap = min(found["end"] + 1, label["end_ms"]) - max(found["start"], label["start_ms"])
            if overlap > 0:
                ranked.append((overlap, -index, index))
        index = max(ranked)[2] if ranked else None
        match = detections[index] if index is not None else None
        if index is not None:
            unused.remove(index)
        expected = plate_key(label["plate"])
        if expected is None:
            result = "labelled_unreadable"
        elif match is None:
            result = "missed_passage"
        elif expected == plate_key(match["text"]):
            result = "exact_full_plate"
        elif match["crop"] is False:
            result = "plate_not_detected"
        elif not plate_key(match["text"]):
            result = "ocr_unreadable"
        else:
            result = "wrong_plate"
        row = {"lighting": label["lighting"], "start_ms": label["start_ms"],
                         "end_ms": label["end_ms"], "result": result,
                         "classification": match["classification"] if match else None,
                         "detected": match is not None}
        if result == "wrong_plate":
            value = plate_key(match["text"])
            lookalikes = str.maketrans("OI", "01")
            row["lookalike_only"] = expected.translate(lookalikes) == value.translate(lookalikes)
        if match and "quality" in match:
            row["quality"] = match["quality"]
        if watchlist is not None:
            key = candidate_key(match)
            status = None
            if key in watchlist:
                status = "unverifiable_label" if expected is None else "correct" if key == expected else "false"
                candidates[status] += 1
            row["offline_watchlist_candidate"] = status
        outcomes.append(row)
    if watchlist is not None:
        candidates["unlabelled_detection"] = sum(candidate_key(detections[i]) in watchlist for i in unused)
    return outcomes, len(unused), candidates
