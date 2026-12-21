"""Advisory checks on recorded observations. Decisions remain with reviewers."""
from collections import defaultdict, deque
from datetime import datetime
from math import asin, cos, radians, sin, sqrt

NEAR_SIMULTANEOUS_SECONDS = 2
MINIMUM_SEPARATION_METRES = 500


def separation(before, after):
    lat1, lat2 = radians(before["latitude"]), radians(after["latitude"])
    dlat = lat2 - lat1
    dlon = radians(after["longitude"] - before["longitude"])
    a = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlon / 2) ** 2
    return 12_742_000 * asin(sqrt(min(1, max(0, a))))


def assess_consistency(timeline, corrected):
    recent = defaultdict(deque)
    for entry in timeline:
        if (entry["id"] in corrected or not entry["captured_at"] or not entry["camera_id"] or entry["read_status"] != "readable"
                or not entry["normalized_plate"] or entry["latitude"] is None or entry["longitude"] is None):
            continue
        recorded = datetime.fromisoformat(entry["captured_at"])
        earlier = recent[entry["normalized_plate"]]
        while earlier and (recorded - earlier[0][0]).total_seconds() > NEAR_SIMULTANEOUS_SECONDS:
            earlier.popleft()
        for _, prior in reversed(earlier):
            if entry["camera_id"] != prior["camera_id"] and separation(prior, entry) >= MINIMUM_SEPARATION_METRES:
                entry["capture_consistency"] = {"compared_sighting_id": prior["id"], "kind": "simultaneous_read"}
                break
        earlier.append((recorded, entry))
