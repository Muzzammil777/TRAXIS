"""Compare consecutive observations against the configured directed network."""

from collections import defaultdict
from functools import lru_cache

from sqlalchemy import select

from .db import CameraLink


def assess_connections(session, timeline):
    if len(timeline) < 2:
        return
    edges = defaultdict(set)
    for start, end in session.execute(select(CameraLink.from_camera_id, CameraLink.to_camera_id)):
        edges[start].add(end)

    @lru_cache(maxsize=None)
    def reachable(start):
        visited = {start}
        pending = [start]
        while pending:
            current = pending.pop()
            targets = edges[current] - visited
            visited.update(targets)
            pending.extend(targets)
        return visited

    for before, after in zip(timeline, timeline[1:]):
        start, end = before["camera_id"], after["camera_id"]
        if before.get("capture_order_uncertain") or after.get("capture_order_uncertain"):
            continue
        if after["elapsed_seconds"] is None:
            status = "time_unavailable"
        elif start is None or end is None:
            status = "camera_unregistered"
        elif start == end:
            status = "same_camera"
        elif end in reachable(start):
            status = "compatible"
        else:
            status = "coverage_unknown"
        after["network_status"] = status
