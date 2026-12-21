"""Aggregate classified passages, recent camera coverage and observed travel intervals."""

from datetime import timedelta

from fastapi import APIRouter, Depends, Request
from pydantic import AwareDatetime
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from .auth import can_view
from .db import Sighting
from .review import private_json
from .traffic import Mode, passage_window

router = APIRouter(prefix="/api")


@router.get("/traffic/analytics", dependencies=[Depends(can_view)])
def analytics(request: Request, start: AwareDatetime, end: AwareDatetime, mode: Mode = "live"):
    filters = passage_window(start, end, mode)
    params = {"start": start, "end": end}
    with Session(request.app.state.engine) as session:
        category = func.coalesce(Sighting.vehicle_category, "unknown")
        categories = session.execute(select(category.label("category"), func.count().label("passages"))
                                     .where(*filters).group_by(category).order_by(category)).mappings().all()
        locations = session.execute(select(Sighting.camera.label("camera"), Sighting.location_name.label("location"),
                                           Sighting.latitude, Sighting.longitude, func.count().label("passages"))
                                    .where(*filters)
                                    .group_by(Sighting.camera, Sighting.location_name, Sighting.latitude, Sighting.longitude)
                                    .order_by(func.count().desc(), Sighting.camera).limit(200)).mappings().all()
        if mode == "replay":
            return private_json({"categories": [dict(row) for row in categories], "locations": [dict(row) for row in locations],
                                 "availability": [], "transitions": []})
        availability = live_availability(session, params, end - start)
        query = text("""
            WITH sequence AS (
                SELECT plate_key,camera_id,observed_at,
                    lead(camera_id) OVER journey AS next_camera,
                    lead(observed_at) OVER journey AS next_time
                FROM traxis.sightings
                WHERE captured_at IS NOT NULL AND observed_at>=:start AND observed_at<:end
                    AND read_status='readable' AND ocr_confidence>=.8 AND camera_id IS NOT NULL AND plate_key IS NOT NULL
                WINDOW journey AS (PARTITION BY plate_key ORDER BY observed_at,id)
            )
            SELECT origin.id AS origin_id,destination.id AS destination_id,
                   origin.name AS origin, destination.name AS destination, count(*) AS pairs,
                   percentile_cont(.5) WITHIN GROUP (ORDER BY extract(epoch FROM next_time-observed_at)) AS median_seconds,
                   percentile_cont(.9) WITHIN GROUP (ORDER BY extract(epoch FROM next_time-observed_at)) AS p90_seconds
            FROM sequence JOIN traxis.camera_links link ON link.from_camera_id=sequence.camera_id AND link.to_camera_id=sequence.next_camera
            JOIN traxis.cameras origin ON origin.id=sequence.camera_id
            JOIN traxis.cameras destination ON destination.id=sequence.next_camera
            WHERE next_time>observed_at AND next_time-observed_at<=interval '60 minutes'
            GROUP BY origin.id,destination.id HAVING count(DISTINCT sequence.plate_key)>=3
            ORDER BY count(*) DESC,origin.name,destination.name LIMIT 50
        """)
        transitions = session.execute(query, params).mappings().all()
        candidates = session.execute(query, {"start": start - timedelta(days=7),
                                             "end": end - timedelta(days=7)}).mappings().all() if transitions else []
        previous = {(row.origin_id,row.destination_id): row.median_seconds for row in candidates}
        changes = []
        for row in transitions:
            baseline = previous.get((row.origin_id,row.destination_id))
            changes.append({key: row[key] for key in ("origin", "destination", "pairs", "median_seconds", "p90_seconds")} |
                           {"previous_median_seconds": baseline,
                            "possible_delay": baseline is not None and row.median_seconds >= max(1.5 * baseline, baseline + 30)})
    return private_json({"categories": [dict(row) for row in categories], "locations": [dict(row) for row in locations],
                         "availability": availability, "transitions": changes})


def live_availability(session, params, duration):
    rows = session.execute(text("""
        WITH ordered AS (
            SELECT camera_id,status,sampled_at,diagnostics->>'run_id' AS run_id,
                   (diagnostics->>'crossings_into')::bigint AS entered,(diagnostics->>'crossings_out')::bigint AS exited,
                   lag(sampled_at) OVER feed AS before,
                   lag(status) OVER feed AS before_status,
                   lag(diagnostics->>'run_id') OVER feed AS before_run,
                   lag((diagnostics->>'crossings_into')::bigint) OVER feed AS before_entered,
                   lag((diagnostics->>'crossings_out')::bigint) OVER feed AS before_exited
            FROM traxis.camera_availability
            WHERE sampled_at>=:start AND sampled_at<:end
            WINDOW feed AS (PARTITION BY camera_id ORDER BY sampled_at)
        ), checked AS (
            SELECT *, before_status='running' AND status='running' AND sampled_at-before<=interval '20 seconds'
                AND run_id=before_run AND entered>=before_entered AND exited>=before_exited AS usable
            FROM ordered
        )
        SELECT camera.id,camera.name,
            count(*) FILTER (WHERE checked.status='running') AS running,
            count(*) FILTER (WHERE checked.status IN ('stale','unavailable','waiting')) AS interrupted,
            count(*) FILTER (WHERE checked.status='stopped') AS stopped,
            (sum(entered-before_entered) FILTER (WHERE usable))::bigint AS entered,
            (sum(exited-before_exited) FILTER (WHERE usable))::bigint AS exited
        FROM traxis.cameras camera LEFT JOIN checked ON checked.camera_id=camera.id
        WHERE camera.source_type='mjpeg' AND (camera.deleted_at IS NULL OR camera.deleted_at>:start)
        GROUP BY camera.id ORDER BY camera.name
    """), params).mappings()
    expected = int(duration // timedelta(seconds=10))
    return [dict(row, unknown=max(0, expected - row.running - row.interrupted - row.stopped)) for row in rows]
