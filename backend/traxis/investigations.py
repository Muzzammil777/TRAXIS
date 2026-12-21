"""Search historical observations without creating a second review path."""

from datetime import timedelta
import re
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import AwareDatetime, BaseModel, Field, model_validator
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .auth import can_manage_cases
from .db import Camera, MissingCase, Sighting
from .observations import sighting_data
from .review import private_json

router = APIRouter(prefix="/api/investigations", dependencies=[Depends(can_manage_cases)])
Identifier = Annotated[int, Field(gt=0, le=2**63 - 1)]
Cursor = Annotated[int | None, Query(gt=0, le=2**63 - 1)]
PAGE_SIZE = 30


class Window(BaseModel):
    start: AwareDatetime
    end: AwareDatetime
    pattern: str | None = Field(default=None, max_length=64)
    camera_id: Identifier | None = None
    location: str | None = Field(default=None, min_length=1, max_length=120)

    @model_validator(mode="after")
    def check_window(self):
        if not timedelta(0) < self.end - self.start <= timedelta(days=31):
            raise ValueError("Choose a range of at most 31 days with the end after the start.")
        if self.pattern is not None:
            self.pattern = self.pattern.upper().replace(" ", "").replace("-", "")
            if (not re.fullmatch(r"[A-Z0-9?]{3,32}", self.pattern) or self.pattern.count("?") > 4
                    or sum(ch != "?" for ch in self.pattern) < 3):
                raise ValueError("Enter at least three known characters and up to four question marks.")
        return self


WINDOW_LOCK = 8491892


def lock_windows(session, *, ingest=False):
    # Readers can ingest concurrently. Serialize creation of a search window
    # with ingest so backfill and late-arriving records share a review queue.
    function = "pg_advisory_xact_lock_shared" if ingest else "pg_advisory_xact_lock"
    session.execute(text(f"SELECT {function}(:key)"), {"key": WINDOW_LOCK})


SCOPED = """
    SELECT search.id AS search_id, watch.id AS watch_id, sighting.id AS sighting_id,
           watch.reason
    FROM traxis.investigations search
    JOIN traxis.missing_cases missing ON missing.id=search.case_id AND missing.closed_at IS NULL
    JOIN traxis.watchlist_entries watch ON watch.case_id=missing.id AND watch.retired_at IS NULL
    JOIN traxis.sightings sighting ON sighting.plate_key LIKE search.plate_pattern
        AND sighting.observed_at >= search.started_at AND sighting.observed_at < search.ended_at
        AND (search.camera_id IS NULL OR search.camera_id=sighting.camera_id)
        AND (search.location_name IS NULL OR search.location_name=sighting.location_name)
    WHERE {scope}
"""


def populate_matches(session, *, investigation_id=None, sighting_id=None):
    if investigation_id is not None:
        scope, identifier = "search.id=:id", investigation_id
    else:
        scope, identifier = "sighting.id=:id", sighting_id
    # Both paths use the same unique sighting/watchlist pair as live intake.
    query = SCOPED.format(scope=scope)
    session.execute(text(f"""
        INSERT INTO traxis.incidents (sighting_id, watchlist_id, watchlist_reason)
        SELECT DISTINCT sighting_id, watch_id, reason FROM ({query}) matches
        ORDER BY watch_id, sighting_id
        ON CONFLICT (sighting_id, watchlist_id) DO NOTHING
    """), {"id": identifier})
    session.execute(text(f"""
        INSERT INTO traxis.investigation_matches (investigation_id, incident_id)
        SELECT matches.search_id, incident.id FROM ({query}) matches
        JOIN traxis.incidents incident ON incident.sighting_id=matches.sighting_id
                                      AND incident.watchlist_id=matches.watch_id
        ON CONFLICT DO NOTHING
    """), {"id": identifier})


def create_investigation(session, case_id, window, actor):
    lock_windows(session)
    case = session.get(MissingCase, case_id, with_for_update=True)
    if case is None:
        raise HTTPException(404, "Case not found.")
    if case.closed_at is not None:
        raise HTTPException(409, "This case is closed.")
    if window.camera_id is not None and session.get(Camera, window.camera_id) is None:
        raise HTTPException(422, "The selected camera does not exist.")
    session.flush()
    identifier = session.scalar(text("""
        INSERT INTO traxis.investigations(case_id,started_at,ended_at,plate_pattern,camera_id,location_name,actor)
        SELECT :case_id,:start,:end,coalesce(:pattern,watch.plate_key),:camera,:location,:actor
        FROM traxis.watchlist_entries watch WHERE watch.case_id=:case_id AND watch.retired_at IS NULL
        RETURNING id
    """), dict(case_id=case_id, start=window.start, end=window.end, camera=window.camera_id,
               location=window.location, pattern=window.pattern.replace("?", "_") if window.pattern else None,
               actor=actor))
    if identifier is None:
        raise HTTPException(409, "The case no longer has an active watchlist entry.")
    populate_matches(session, investigation_id=identifier)
    return identifier


@router.post("/{case_id}", status_code=201)
def create(case_id: Identifier, body: Window, request: Request):
    with Session(request.app.state.engine) as session, session.begin():
        identifier = create_investigation(session, case_id, body, request.state.actor)
    return private_json({"id": identifier}, 201)


@router.get("/{case_id}")
def list_searches(case_id: Identifier, request: Request, before: Cursor = None):
    with Session(request.app.state.engine) as session:
        rows = session.execute(text("""
            SELECT id,started_at,ended_at,plate_pattern,camera_id,location_name
            FROM traxis.investigations WHERE case_id=:case_id AND id < :before
            ORDER BY id DESC LIMIT 31
        """), {"case_id": case_id, "before": before or 2**63 - 1}).mappings().all()
    items = [dict(row, started_at=row.started_at.isoformat(), ended_at=row.ended_at.isoformat(),
                  plate_pattern=row.plate_pattern.replace("_", "?")) for row in rows[:PAGE_SIZE]]
    return private_json({"items": items, "next_before": rows[PAGE_SIZE - 1].id if len(rows) > PAGE_SIZE else None})


@router.get("/{case_id}/{investigation_id}")
def candidates(case_id: Identifier, investigation_id: Identifier,
               request: Request, after: Cursor = None, untimed: bool = False):
    with Session(request.app.state.engine) as session:
        search = session.execute(text("""
            SELECT * FROM traxis.investigations WHERE id=:search AND case_id=:case
        """), {"search": investigation_id, "case": case_id}).mappings().one_or_none()
        if search is None:
            raise HTTPException(404, "Investigation not found.")
        if untimed:
            query = (select(Sighting).where(Sighting.observed_at.is_(None),
                                          Sighting.plate_key.like(search.plate_pattern)).order_by(Sighting.id))
            if search.camera_id is not None:
                query = query.where(Sighting.camera_id == search.camera_id)
            if search.location_name is not None:
                query = query.where(Sighting.location_name == search.location_name)
            if after is not None:
                query = query.where(Sighting.id > after)
            sightings = list(session.scalars(query.limit(PAGE_SIZE + 1)))
            return private_json({"items": [sighting_data(row) for row in sightings[:PAGE_SIZE]],
                                 "next_after": sightings[PAGE_SIZE - 1].id if len(sightings) > PAGE_SIZE else None})
        params = {"search": investigation_id, "after": after}
        rows = session.execute(text("""
            SELECT i.id AS incident_id,i.status,i.decision_reason,s.id AS sighting_id,
                   (SELECT corrected FROM traxis.plate_corrections WHERE sighting_id=s.id
                    ORDER BY id DESC LIMIT 1) AS corrected_plate
            FROM traxis.investigation_matches membership
            JOIN traxis.incidents i ON i.id=membership.incident_id
            JOIN traxis.sightings s ON s.id=i.sighting_id
            WHERE membership.investigation_id=:search AND (
                CAST(:after AS bigint) IS NULL OR (s.observed_at,s.id) > (
                    SELECT anchor.observed_at,anchor.id FROM traxis.sightings anchor
                    JOIN traxis.incidents anchor_incident ON anchor_incident.sighting_id=anchor.id
                    JOIN traxis.investigation_matches anchor_membership ON anchor_membership.incident_id=anchor_incident.id
                    WHERE anchor_membership.investigation_id=:search AND anchor_incident.id=:after
                )
            )
            ORDER BY s.observed_at,s.id LIMIT 31
        """), params).mappings().all()
        ids = [row.sighting_id for row in rows[:PAGE_SIZE]]
        sightings = {row.id: sighting_data(row) for row in session.scalars(select(Sighting).where(Sighting.id.in_(ids)))}
        items = [dict(row, sighting=sightings[row.sighting_id]) for row in rows[:PAGE_SIZE]]
    return private_json({"items": items, "next_after": rows[PAGE_SIZE - 1].incident_id if len(rows) > PAGE_SIZE else None})


LOOKALIKE = {"O": "0", "0": "O", "I": "1", "1": "I", "B": "8", "8": "B", "S": "5", "5": "S"}


def plate_variants(pattern):
    if "_" in pattern:
        return []
    return [pattern[:index] + LOOKALIKE[char] + pattern[index + 1:]
            for index, char in enumerate(pattern) if char in LOOKALIKE]


@router.get("/{case_id}/{investigation_id}/lookalikes")
def lookalikes(case_id: Identifier, investigation_id: Identifier, request: Request):
    with Session(request.app.state.engine) as session:
        search = session.execute(text("""
            SELECT plate_pattern,started_at,ended_at,camera_id,location_name FROM traxis.investigations
            WHERE id=:search AND case_id=:case
        """), {"search": investigation_id, "case": case_id}).mappings().one_or_none()
        if search is None:
            raise HTTPException(404, "Investigation not found.")
        variants = plate_variants(search.plate_pattern)
        if not variants:
            return private_json({"items": [], "truncated": False})
        query = select(Sighting).where(
            Sighting.plate_key.in_(variants), Sighting.observed_at >= search.started_at,
            Sighting.observed_at < search.ended_at,
        )
        if search.camera_id is not None:
            query = query.where(Sighting.camera_id == search.camera_id)
        if search.location_name is not None:
            query = query.where(Sighting.location_name == search.location_name)
        rows = list(session.scalars(query.order_by(Sighting.observed_at, Sighting.id).limit(PAGE_SIZE + 1)))
        return private_json({"items": [sighting_data(row) for row in rows[:PAGE_SIZE]], "truncated": len(rows) > PAGE_SIZE})
