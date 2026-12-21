"""Coverage-gated parking estimates based on calibrated crossing counters."""

from datetime import datetime, timedelta, timezone
import json
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, StringConstraints, model_validator
from sqlalchemy import text

from .auth import can_admin, can_view
from .investigations import Identifier
from .review import private_json

router = APIRouter(prefix="/api")
MAX_SAMPLE_GAP = timedelta(seconds=20)
MAX_BASELINE_AGE = timedelta(hours=24)
MAX_BASELINES = 30


class ParkingInput(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    capacity: Annotated[int, Field(ge=1, le=100000)]
    occupied: Annotated[int, Field(ge=0, le=100000)]
    camera_ids: list[Identifier] = Field(min_length=1, max_length=12)
    gates_verified: Literal[True]

    @model_validator(mode="after")
    def consistent(self):
        if self.occupied > self.capacity:
            raise ValueError("Starting occupancy cannot exceed capacity.")
        if len(set(self.camera_ids)) != len(self.camera_ids):
            raise ValueError("Select each gate once.")
        return self


@router.post("/admin/parking", dependencies=[Depends(can_admin)])
def record_baseline(request: Request, body: ParkingInput):
    now = datetime.now(timezone.utc)
    with request.app.state.engine.begin() as db:
        db.execute(text("SELECT pg_advisory_xact_lock(99812)"))
        count = db.scalar(text("SELECT count(*) FROM traxis.parking_baselines WHERE name<>:name"),
                          {"name": body.name})
        if count >= MAX_BASELINES:
            raise HTTPException(422, "The maximum number of parking areas has been reached.")
        rows = db.execute(text("""
            SELECT camera.id, latest.sampled_at, latest.diagnostics
            FROM traxis.cameras camera
            JOIN LATERAL (
                SELECT configuration FROM traxis.camera_calibrations
                WHERE camera_id=camera.id ORDER BY revision DESC LIMIT 1
            ) calibration ON true
            JOIN LATERAL (
                SELECT sampled_at, status, diagnostics FROM traxis.camera_availability
                WHERE camera_id=camera.id ORDER BY sampled_at DESC LIMIT 1
            ) latest ON true
            WHERE camera.id=ANY(CAST(:ids AS bigint[])) AND camera.source_type='mjpeg'
              AND camera.mode='running' AND camera.deleted_at IS NULL
              AND jsonb_typeof(calibration.configuration->'crossing')='array'
              AND latest.status='running' AND latest.diagnostics->>'revision'=camera.revision::text
              AND latest.sampled_at >= :since
        """), {"ids": body.camera_ids, "since": now - MAX_SAMPLE_GAP}).mappings().all()
        if len(rows) != len(body.camera_ids):
            raise HTTPException(409, "Every selected gate must have a crossing line and fresh running diagnostics.")
        gates = []
        for row in rows:
            metrics = row.diagnostics
            if metrics.get("revision") is None or not metrics.get("run_id") or any(
                type(metrics.get(key)) is not int for key in ("crossings_into", "crossings_out")
            ):
                raise HTTPException(409, "Wait for comparable counter samples from every gate.")
            gates.append({"camera_id": row.id, "sampled_at": row.sampled_at.isoformat(),
                          "run_id": metrics["run_id"], "revision": metrics["revision"],
                          "entered": metrics["crossings_into"], "exited": metrics["crossings_out"]})
        identifier = db.scalar(text("""
            INSERT INTO traxis.parking_baselines(name,capacity,occupied,observed_at,recorded_by,gates)
            VALUES(:name,:capacity,:occupied,:now,:actor,CAST(:gates AS jsonb))
            ON CONFLICT(name) DO UPDATE SET capacity=excluded.capacity,occupied=excluded.occupied,
              observed_at=excluded.observed_at,recorded_by=excluded.recorded_by,gates=excluded.gates
            RETURNING id
        """), dict(name=body.name, capacity=body.capacity, occupied=body.occupied, now=now,
                   actor=request.state.actor, gates=json.dumps(gates)))
    return private_json({"id": identifier}, 201)


def estimate(db, site, now):
    if now - site.observed_at > MAX_BASELINE_AGE:
        return None, "Starting occupancy is older than one day."
    recent = {row.id: row for row in db.execute(text("""
        SELECT id,mode,revision,deleted_at FROM traxis.cameras WHERE id=ANY(CAST(:ids AS bigint[]))
    """), {"ids": [gate["camera_id"] for gate in site.gates]})}
    total = site.occupied
    for gate in site.gates:
        camera = recent.get(gate["camera_id"])
        if camera is None or camera.deleted_at or camera.mode != "running" or camera.revision != gate["revision"]:
            return None, "A gate changed or stopped after the starting count."
        sample_at = datetime.fromisoformat(gate["sampled_at"])
        state = db.execute(text("""
            WITH readings AS (
                SELECT sampled_at,status,diagnostics->>'run_id' AS run_id,
                    (diagnostics->>'revision')::integer AS revision,
                    (diagnostics->>'crossings_into')::bigint AS entered,
                    (diagnostics->>'crossings_out')::bigint AS exited
                FROM traxis.camera_availability WHERE camera_id=:id AND sampled_at>:sample AND sampled_at<=:now
            ), ordered AS (
                SELECT *,lag(sampled_at,1,:sample) OVER timeline AS previous_sample,
                    lag(entered,1,:before_in) OVER timeline AS previous_in,
                    lag(exited,1,:before_out) OVER timeline AS previous_out
                FROM readings WINDOW timeline AS (ORDER BY sampled_at)
            )
            SELECT coalesce(max(sampled_at),:sample) AS last_sample,
                coalesce(bool_and(status='running' AND run_id IS NOT DISTINCT FROM :run
                    AND revision IS NOT DISTINCT FROM :rev
                    AND sampled_at-previous_sample<=interval '20 seconds'
                    AND entered IS NOT NULL AND exited IS NOT NULL
                    AND entered>=previous_in AND exited>=previous_out),true) AS continuous,
                coalesce(max(entered),:before_in) AS entered,
                coalesce(max(exited),:before_out) AS exited
            FROM ordered
        """), {"id": gate["camera_id"], "sample": sample_at, "now": now,
               "run": gate["run_id"], "rev": gate["revision"], "before_in": gate["entered"], "before_out": gate["exited"]}).one()
        if not state.continuous:
            return None, "Coverage or a crossing counter was interrupted. Record a new starting count."
        if now - state.last_sample > MAX_SAMPLE_GAP:
            return None, "A gate no longer has fresh crossing samples."
        total += (state.entered - gate["entered"]) - (state.exited - gate["exited"])
    if not 0 <= total <= site.capacity:
        return None, "Crossing counts no longer agree with the recorded capacity."
    return total, None


@router.get("/traffic/parking", dependencies=[Depends(can_view)])
def parking(request: Request):
    now = datetime.now(timezone.utc)
    with request.app.state.engine.connect() as db:
        sites = db.execute(text("""
            SELECT id,name,capacity,occupied,observed_at,gates FROM traxis.parking_baselines ORDER BY name
        """)).all()
        result = []
        for site in sites:
            occupied, reason = estimate(db, site, now)
            result.append({"id": site.id, "name": site.name, "capacity": site.capacity, "estimated_occupied": occupied,
                           "available_spaces": site.capacity - occupied if occupied is not None else None,
                           "baseline_at": site.observed_at.isoformat(), "reason": reason})
    return private_json(result)
