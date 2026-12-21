"""A weekly seasonal baseline with live coverage prerequisites."""

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import AwareDatetime
from sqlalchemy import text

from .auth import can_view
from .review import private_json

router = APIRouter(prefix="/api")


@router.get("/traffic/forecast", dependencies=[Depends(can_view)])
def forecast(request: Request, after: AwareDatetime | None = None):
    anchor = (after or datetime.now(timezone.utc)).astimezone(timezone.utc)
    if not 2000 <= anchor.year <= datetime.now(timezone.utc).year + 1:
        raise HTTPException(422, "Choose a supported forecast date.")
    slot = anchor.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    with request.app.state.engine.connect() as db:
        counts = db.execute(text("""
            WITH fleet AS (
                SELECT id FROM traxis.cameras WHERE source_type='mjpeg' AND deleted_at IS NULL
            ), windows AS (
                SELECT (CAST(:slot AS timestamptz) - week * interval '7 days') AS start_at
                FROM generate_series(1,4) AS week
            ), comparable AS (
                SELECT windows.start_at FROM windows
                WHERE EXISTS (SELECT 1 FROM fleet)
                AND NOT EXISTS (
                    SELECT 1 FROM fleet WHERE NOT EXISTS (
                        SELECT 1 FROM traxis.camera_availability history
                        WHERE history.camera_id=fleet.id AND history.sampled_at>=windows.start_at
                          AND history.sampled_at<windows.start_at+interval '1 hour'
                        GROUP BY history.camera_id
                        HAVING count(*) FILTER (WHERE history.status='running')>=342
                           AND count(*) FILTER (WHERE history.status <> 'running')=0
                    )
                )
            )
            SELECT comparable.start_at,count(sightings.id) AS passages FROM comparable
            LEFT JOIN traxis.sightings sightings
              ON sightings.camera_id IN (SELECT id FROM fleet)
             AND sightings.captured_at IS NOT NULL AND sightings.observed_at>=comparable.start_at
             AND sightings.observed_at<comparable.start_at+interval '1 hour'
            GROUP BY comparable.start_at ORDER BY comparable.start_at
        """), {"slot": slot}).all()
    response = {"slot": slot.isoformat(), "weeks": len(counts), "estimate": None, "low": None, "high": None,
                "method": "weekly seasonal mean"}
    if len(counts) >= 3:
        values = [row.passages for row in counts]
        response.update(estimate=round(sum(values) / len(values)), low=min(values), high=max(values))
    return private_json(response)
