"""Camera calibration, historical availability and estimated coverage."""

from datetime import datetime, timedelta, timezone
import json
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import AwareDatetime, BaseModel, Field, model_validator
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from .auth import can_admin, can_view
from .db import Camera
from .investigations import Identifier
from .review import private_json

router = APIRouter(prefix="/api")
Normalized = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
Longitude = Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)]
Latitude = Annotated[float, Field(ge=-85, le=85, allow_inf_nan=False)]
WorldPoint = tuple[Longitude, Latitude]
ImagePoint = tuple[Normalized, Normalized]
SAMPLE_SECONDS = 10
QUALITY_FIELDS = ("reconnects", "malformed_frames", "dropped", "rate_hz", "frame_age_ms", "quality",
                  "crossings_into", "crossings_out", "run_id", "revision")


def orientation(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def valid_polygon(points):
    if len(set(points)) != len(points):
        return False
    edges = list(zip(points, points[1:] + points[:1]))
    if abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in edges)) < 1e-12:
        return False
    for index, (a, b) in enumerate(edges):
        for c, d in edges[index + 1:]:
            if {a, b} & {c, d}:
                continue
            crosses = orientation(a, b, c) * orientation(a, b, d) < 0 and orientation(c, d, a) * orientation(c, d, b) < 0
            if crosses:
                return False
    return True


def contains(points, x, y):
    inside = False
    for (ax, ay), (bx, by) in zip(points, points[1:] + points[:1]):
        if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
            inside = not inside
    return inside


class Calibration(BaseModel):
    expected_camera_revision: int = Field(ge=0)
    heading: float | None = Field(default=None, ge=0, lt=360, allow_inf_nan=False)
    field_of_view: float | None = Field(default=None, gt=0, le=180, allow_inf_nan=False)
    roi: list[ImagePoint] | None = Field(default=None, min_length=3, max_length=20)
    crossing: tuple[ImagePoint, ImagePoint] | None = None
    coverage: list[WorldPoint] | None = Field(default=None, min_length=3, max_length=20)
    coverage_verified: bool = False
    adaptive_sampling: bool = False
    focus_detection: bool = False

    @model_validator(mode="after")
    def validate_geometry(self):
        if self.roi and not valid_polygon(self.roi) or self.coverage and not valid_polygon(self.coverage):
            raise ValueError("Use a simple polygon with at least three distinct points.")
        if self.crossing and self.crossing[0] == self.crossing[1]:
            raise ValueError("A crossing line needs two distinct points.")
        if self.coverage_verified and not self.coverage:
            raise ValueError("Add the field-checked coverage polygon first.")
        if self.adaptive_sampling and not self.roi:
            raise ValueError("Draw a detection region before enabling adaptive sampling.")
        if self.focus_detection and not self.roi:
            raise ValueError("Draw a detection region before focusing detection.")
        return self


class FrameQuality(BaseModel):
    mean_brightness: float = Field(ge=0, le=255, allow_inf_nan=False)
    sharpness: float = Field(ge=0, le=100000, allow_inf_nan=False)
    highlight_fraction: float = Field(ge=0, le=1, allow_inf_nan=False)
    low_light_fraction: float = Field(ge=0, le=1, allow_inf_nan=False)
    unchanged_seconds: float = Field(ge=0, le=864000, allow_inf_nan=False)


def current_calibrations(session, ids):
    rows = session.execute(text("""
        SELECT DISTINCT ON (camera_id) camera_id,revision,configuration,configured_at
        FROM traxis.camera_calibrations WHERE camera_id=ANY(CAST(:ids AS bigint[]))
        ORDER BY camera_id,revision DESC
    """), {"ids": ids}).mappings()
    return {row.camera_id: dict(row, configured_at=row.configured_at.isoformat()) for row in rows}


@router.get("/cameras/{camera_id}/calibration", dependencies=[Depends(can_admin)])
def get_calibration(camera_id: Identifier, request: Request):
    with Session(request.app.state.engine) as session:
        camera = session.get(Camera, camera_id)
        if camera is None or camera.deleted_at is not None:
            raise HTTPException(404, "Camera not found.")
        prior = current_calibrations(session, [camera_id]).get(camera_id)
    return private_json({"camera_revision": camera.revision, "calibration": prior})


@router.post("/cameras/{camera_id}/calibration", dependencies=[Depends(can_admin)])
def save_calibration(camera_id: Identifier, body: Calibration, request: Request):
    state = request.app.state
    with Session(state.engine) as session, session.begin():
        camera = session.get(Camera, camera_id, with_for_update=True)
        if camera is None or camera.deleted_at is not None:
            raise HTTPException(404, "Camera not found.")
        if camera.revision != body.expected_camera_revision:
            raise HTTPException(409, "Camera settings changed. Reload the calibration before saving.")
        camera.revision += 1
        revision, mode, source_type = camera.revision, camera.mode, camera.source_type
        session.execute(text("""
            INSERT INTO traxis.camera_calibrations(camera_id,revision,actor,configuration)
            VALUES(:id,:revision,:actor,CAST(:configuration AS jsonb))
        """), {"id": camera_id, "revision": revision, "actor": request.state.actor,
               "configuration": body.model_dump_json(exclude={"expected_camera_revision"})})
    with state.preview_lock:
        current = state.camera_revisions.get(camera_id)
        if source_type != "phone" and (not current or current[0] < revision):
            state.camera_revisions[camera_id] = (revision, mode)
            state.previews.pop(camera_id, None)
    return private_json({"camera_revision": revision})


def capture_sample(state, now=None):
    from .operations import camera_health

    observed_at = now or datetime.now(timezone.utc)
    rows = camera_health(state)
    values = [{
        "camera": row["id"], "at": observed_at,
        "status": row["status"] if row["status"] != "waiting" or row["worker_status"] == "offline" else "unknown",
        "metrics": json.dumps({key: row[key] for key in QUALITY_FIELDS if key in row}),
    } for row in rows if row["source_type"] == "mjpeg"]
    if values:
        with state.engine.begin() as db:
            db.execute(text("""
                INSERT INTO traxis.camera_availability(camera_id,sampled_at,status,diagnostics)
                VALUES(:camera,:at,:status,CAST(:metrics AS jsonb)) ON CONFLICT DO NOTHING
            """), values)
            db.execute(text("DELETE FROM traxis.camera_availability WHERE sampled_at < :cutoff"),
                       {"cutoff": observed_at - timedelta(days=31)})


async def sample_camera_history(state, stopped):
    while not stopped.is_set():
        try:
            await run_in_threadpool(capture_sample, state)
        except SQLAlchemyError:
            logging.warning("Camera history sample unavailable.")
        await run_in_threadpool(stopped.wait, SAMPLE_SECONDS)


@router.get("/cameras/{camera_id}/quality", dependencies=[Depends(can_view)])
def quality(camera_id: Identifier, request: Request, end: AwareDatetime | None = None):
    until = end or datetime.now(timezone.utc)
    with Session(request.app.state.engine) as session:
        rows = session.execute(text("""
            SELECT sampled_at,status,diagnostics FROM traxis.camera_availability
            WHERE camera_id=:camera AND sampled_at>=:start AND sampled_at<:end ORDER BY sampled_at
        """), {"camera": camera_id, "start": until - timedelta(hours=1), "end": until}).mappings().all()
    series = [dict(row, sampled_at=row.sampled_at.isoformat()) for row in rows]
    unknown_samples = max(0, 360 - sum(row.status != "unknown" for row in rows))
    return private_json({"samples": series, "unknown_samples": unknown_samples, "sample_seconds": SAMPLE_SECONDS})


class CoverageArea(BaseModel):
    boundary: list[WorldPoint] = Field(min_length=3, max_length=20)
    at: AwareDatetime | None = None

    @model_validator(mode="after")
    def valid_area(self):
        if not valid_polygon(self.boundary):
            raise ValueError("Use a simple monitoring boundary with at least three distinct points.")
        return self


def calculate_cells(boundary, sources):
    min_lon, max_lon = min(p[0] for p in boundary), max(p[0] for p in boundary)
    min_lat, max_lat = min(p[1] for p in boundary), max(p[1] for p in boundary)
    cells = []
    for row in range(20):
        for col in range(20):
            x = min_lon + (max_lon - min_lon) * (col + .5) / 20
            y = max_lat - (max_lat - min_lat) * (row + .5) / 20
            if not contains(boundary, x, y):
                continue
            statuses = [source["status"] for source in sources if contains(source["coverage"], x, y)]
            active = statuses.count("running")
            grade = ("overlap" if active > 1 else "covered" if active else "blind_spot" if not statuses
                     else "availability_unknown" if "unknown" in statuses else "outage")
            cells.append({"row": row, "column": col, "status": grade})
    return cells


@router.post("/coverage", dependencies=[Depends(can_view)])
def coverage(body: CoverageArea, request: Request):
    state = request.app.state
    at = body.at or datetime.now(timezone.utc)
    if at > datetime.now(timezone.utc):
        raise HTTPException(422, "Choose a time in the past.")
    from .operations import camera_health
    live = {row["id"]: row["status"] for row in camera_health(state)} if body.at is None else {}
    with Session(state.engine) as session:
        rows = session.execute(text("""
            SELECT camera.id,camera.name,cal.configuration,health.status
            FROM traxis.cameras camera
            JOIN LATERAL (
                SELECT configuration FROM traxis.camera_calibrations
                WHERE camera_id=camera.id AND configured_at<=:at ORDER BY revision DESC LIMIT 1
            ) cal ON TRUE
            LEFT JOIN LATERAL (
                SELECT status FROM traxis.camera_availability WHERE camera_id=camera.id
                AND sampled_at<=:at AND sampled_at>:since ORDER BY sampled_at DESC LIMIT 1
            ) health ON TRUE
            WHERE camera.source_type='mjpeg' AND (camera.deleted_at IS NULL OR camera.deleted_at>:at)
        """), {"at": at, "since": at - timedelta(seconds=2*SAMPLE_SECONDS)}).mappings()
        sources = []
        for row in rows:
            geometry = row.configuration.get("coverage")
            if not geometry:
                continue
            status = live.get(row.id, row.status or "unknown")
            sources.append({"id": row.id, "name": row.name, "coverage": geometry,
                            "verified": row.configuration["coverage_verified"],
                            "status": "unknown" if status in ("waiting", "connecting", "tested") else status})
    return private_json({"at": at.isoformat(), "sources": sources, "cells": calculate_cells(body.boundary, sources),
                         "grid_size": 20})
