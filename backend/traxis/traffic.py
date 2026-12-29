"""Aggregate stored passages by observation time."""

from datetime import timedelta, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import AwareDatetime
from sqlalchemy import case, distinct, func, select, tuple_
from sqlalchemy.orm import Session

from .auth import can_view
from .db import Camera, Sighting
from .operations import camera_health, private_json
from .review import with_review_statuses


router = APIRouter(prefix="/api")
HOUR = timedelta(hours=1)
Mode = Literal["live", "replay", "all"]
Identifier = Annotated[int | None, Query(ge=1, le=2**63 - 1)]


def passage_window(start, end, mode):
    if not timedelta(0) < end - start <= timedelta(days=31):
        raise HTTPException(422, "Choose an end after the start and a range of up to 31 days.")
    predicates = [Sighting.observed_at >= start, Sighting.observed_at < end]
    if mode == "live":
        predicates.append(Sighting.captured_at.is_not(None))
    elif mode == "replay":
        predicates.append(Sighting.captured_at.is_(None))
    return predicates


@router.get("/traffic", dependencies=[Depends(can_view)])
def traffic(request: Request, start: AwareDatetime, end: AwareDatetime, mode: Mode = "live"):
    predicates = passage_window(start, end, mode)
    state = request.app.state
    label = case((Sighting.camera_id.is_(None), Sighting.camera), else_=Camera.name)
    slot = func.date_trunc("hour", Sighting.observed_at, "UTC")
    query = (select(
        Sighting.camera_id, label.label("camera"), slot.label("hour"), func.count().label("passages"),
        func.count(distinct(Sighting.plate_key)).filter(Sighting.read_status == "readable").label("distinct_readable"),
        func.count().filter(Sighting.read_status == "unreadable").label("unreadable"),
        func.count().filter(Sighting.read_status == "uncertain").label("uncertain"),
    ).outerjoin(Camera, Camera.id == Sighting.camera_id).where(*predicates)
        .group_by(func.grouping_sets(tuple_(Sighting.camera_id, label), tuple_(slot), tuple_())))
    counts = ("passages", "distinct_readable", "unreadable", "uncertain")
    hourly = {}
    cameras = []
    with Session(state.engine) as session:
        for row in session.execute(query):
            metrics = {key: getattr(row, key) for key in counts}
            if row.hour is not None:
                hourly[row.hour] = row.passages
            elif row.camera is not None:
                cameras.append(dict(metrics, id=row.camera_id, name=row.camera))
            else:
                totals = metrics
    hour = start.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)
    volume = []
    while hour < end:
        volume.append({"hour": hour.isoformat(), "passages": hourly.get(hour, 0)})
        hour += HOUR
    health = [{key: row.get(key) for key in ("id", "name", "source_type", "status", "frame_at", "needs_recording_time")}
              for row in camera_health(state)]
    counted = {row["id"] for row in cameras}
    for row in health:
        source = "live" if row["source_type"] in {"mjpeg", "phone"} else "replay"
        if row["id"] not in counted and mode in {source, "all"}:
            cameras.append(dict.fromkeys(counts, 0) | {"id": row["id"], "name": row["name"]})
    return private_json({"totals": totals, "cameras": sorted(cameras, key=lambda row: (row["name"], row["id"] or 0)),
                         "hourly": volume, "camera_health": health})


@router.get("/traffic/sightings", dependencies=[Depends(can_view)])
def traffic_sightings(request: Request, start: AwareDatetime, end: AwareDatetime, mode: Mode = "live",
                      camera_id: Identifier = None, legacy_camera: Annotated[str | None, Query(
                          min_length=1, max_length=120)] = None, before: Identifier = None):
    predicates = passage_window(start, end, mode)
    if (camera_id is None) == (legacy_camera is None):
        raise HTTPException(422, "Select one camera.")
    if camera_id is not None:
        predicates.append(Sighting.camera_id == camera_id)
    else:
        predicates.extend((Sighting.camera_id.is_(None), Sighting.camera == legacy_camera))
    if before is not None:
        predicates.append(Sighting.id < before)
    limit = 50
    query = select(Sighting).where(*predicates).order_by(Sighting.id.desc()).limit(limit + 1)
    with Session(request.app.state.engine) as session:
        rows = list(session.scalars(query))
        return private_json({"items": with_review_statuses(session, rows[:limit]),
                             "next_before": rows[limit - 1].id if len(rows) > limit else None})
