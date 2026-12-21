from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import AwareDatetime, BaseModel, StringConstraints, model_validator
from sqlalchemy import and_, func, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from .auth import can_review, can_view
from .camera_network import assess_connections
from .case_consistency import assess_consistency
from .config import review_minutes
from .db import Incident, MissingCase, Notification, Sighting, WatchlistEntry
from .notifications import notification_request
from .observations import plate_key, sighting_data


router = APIRouter(prefix="/api")
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300, pattern=r"^[^\x00]+$")]
Cursor = Annotated[int | None, Query(gt=0, le=2**63 - 1)]


def private_json(payload, status_code=200):
    return JSONResponse(payload, status_code=status_code, headers={"Cache-Control": "private, no-store"})


def match_sighting(session, sighting_id, key, observed_at):
    if key is None:
        return
    when = observed_at or datetime.now(timezone.utc)
    active = select(WatchlistEntry.id, WatchlistEntry.reason).where(
        WatchlistEntry.plate_key == key, WatchlistEntry.retired_at.is_(None), WatchlistEntry.active_from <= when,
        or_(WatchlistEntry.active_until.is_(None), WatchlistEntry.active_until > when),
    ).order_by(WatchlistEntry.id).with_for_update()
    matches = [{"sighting_id": sighting_id, "watchlist_id": entry_id, "watchlist_reason": reason}
               for entry_id, reason in session.execute(active)]
    if matches:
        session.execute(insert(Incident).values(matches)
                        .on_conflict_do_nothing(index_elements=[Incident.sighting_id, Incident.watchlist_id]))


def with_review_statuses(session, rows):
    statuses = {}
    if rows:
        for sighting_id, status in session.execute(select(Incident.sighting_id, Incident.status)
                                                   .where(Incident.sighting_id.in_([row.id for row in rows]))):
            statuses.setdefault(sighting_id, set()).add(status)
    return [dict(sighting_data(row), review_statuses=sorted(statuses.get(row.id, ()))) for row in rows]


def case_timeline(session, case_id):
    query = (select(Sighting).join(Incident, Incident.sighting_id == Sighting.id)
             .join(WatchlistEntry, WatchlistEntry.id == Incident.watchlist_id)
             .where(WatchlistEntry.case_id == case_id, Incident.status == "confirmed")
             .order_by(Sighting.observed_at.asc().nulls_last(), Sighting.id.asc()))
    corrected_plate = text("EXISTS (SELECT 1 FROM traxis.plate_corrections correction "
                           "WHERE correction.sighting_id=traxis.sightings.id)")
    timeline = []
    corrected = set()
    previous = None
    latest = None
    for row, has_correction in session.execute(query.add_columns(corrected_plate)):
        if has_correction:
            corrected.add(row.id)
        interval = (row.observed_at - previous).total_seconds() if row.observed_at and previous else None
        entry = dict(sighting_data(row), elapsed_seconds=interval)
        if interval == 0:
            timeline[-1]["capture_order_uncertain"] = True
            entry["capture_order_uncertain"] = True
            entry["elapsed_seconds"] = None
        timeline.append(entry)
        if row.observed_at is not None:
            latest = entry
        previous = row.observed_at
    assess_connections(session, timeline)
    assess_consistency(timeline, corrected)
    return {"timeline": timeline, "last_verified_sighting": latest or (timeline[-1] if timeline else None)}


class FlagInput(BaseModel):
    plate: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)]
    reason: Reason
    active_from: AwareDatetime
    active_until: AwareDatetime

    @model_validator(mode="after")
    def valid_flag(self):
        if not plate_key(self.plate) or self.active_until <= self.active_from:
            raise ValueError("Enter a valid plate and an end time after the start time.")
        return self


class Decision(BaseModel):
    status: Literal["confirmed", "dismissed"]
    reason: Reason
    notify_owner: bool = False


@router.get("/review/access", dependencies=[Depends(can_review)])
def review_access(request: Request):
    return private_json({"reviewer": request.state.actor})


def watchlist_data(row):
    return {
        "id": row.id, "case_id": row.case_id, "category": row.category, "plate": row.plate, "reason": row.reason,
        "active_from": row.active_from.isoformat(),
        "active_until": row.active_until.isoformat() if row.active_until else None,
        "retired": row.retired_at is not None,
    }


@router.get("/watchlist", dependencies=[Depends(can_review)])
def watchlist(request: Request, before: Cursor = None):
    query = select(WatchlistEntry).order_by(WatchlistEntry.id.desc()).limit(51)
    if before is not None:
        query = query.where(WatchlistEntry.id < before)
    with Session(request.app.state.engine) as session:
        rows = list(session.scalars(query))
        return private_json({"items": [watchlist_data(row) for row in rows[:50]],
                             "next_before": rows[49].id if len(rows) > 50 else None})


@router.post("/watchlist", dependencies=[Depends(can_review)])
def create_flag(body: FlagInput, request: Request):
    with Session(request.app.state.engine) as session, session.begin():
        row = WatchlistEntry(**body.model_dump(), category="flagged", plate_key=plate_key(body.plate))
        session.add(row)
        session.flush()
        return private_json(watchlist_data(row), 201)


@router.post("/watchlist/{entry_id}/retire", dependencies=[Depends(can_review)])
def retire_flag(entry_id: int, request: Request):
    with Session(request.app.state.engine) as session, session.begin():
        row = session.scalar(update(WatchlistEntry).where(
            WatchlistEntry.id == entry_id, WatchlistEntry.category == "flagged"
        ).values(retired_at=func.coalesce(WatchlistEntry.retired_at, func.now())).returning(WatchlistEntry))
        if row is None:
            raise HTTPException(404, "Flagged entry not found.")
        return private_json(watchlist_data(row))


def incident_data(row, category, case_id, sighting, closed_at, email_verified_at, notification_id):
    return {
        "id": row.id, "category": category, "case_id": case_id, "watchlist_reason": row.watchlist_reason,
        "status": row.status, "reviewer": row.reviewer, "decision_reason": row.decision_reason,
        "reviewed_at": row.reviewed_at.isoformat() if row.reviewed_at else None,
        "sighting": sighting_data(sighting), "received_at": sighting.created_at.isoformat(),
        "case_open": case_id is not None and closed_at is None,
        "verified_email_available": case_id is not None and email_verified_at is not None,
        "notification_requested": notification_id is not None,
        "review_overdue": row.status == "pending" and sighting.created_at <= datetime.now(timezone.utc) -
            timedelta(minutes=review_minutes()),
    }


def incidents_query():
    return (select(Incident, WatchlistEntry.category, WatchlistEntry.case_id, Sighting, MissingCase.closed_at,
                   MissingCase.email_verified_at, Notification.id)
            .join(WatchlistEntry, WatchlistEntry.id == Incident.watchlist_id)
            .join(Sighting, Sighting.id == Incident.sighting_id)
            .outerjoin(MissingCase, MissingCase.id == WatchlistEntry.case_id)
            .outerjoin(Notification, and_(Notification.case_id == MissingCase.id, Notification.sighting_id == Sighting.id,
                                          Notification.channel == "email")))


@router.get("/incidents", dependencies=[Depends(can_view)])
def incidents(request: Request, status: Literal["pending", "confirmed", "dismissed"] = "pending",
              before: Cursor = None):
    query = incidents_query().where(Incident.status == status).order_by(Incident.id.desc()).limit(51)
    if status == "pending":
        query = query.where(MissingCase.closed_at.is_(None))
    if before is not None:
        query = query.where(Incident.id < before)
    with Session(request.app.state.engine) as session:
        rows = session.execute(query).all()
        return private_json({"items": [incident_data(*row) for row in rows[:50]],
                             "next_before": rows[49][0].id if len(rows) > 50 else None})


@router.post("/incidents/{incident_id}/decision", dependencies=[Depends(can_review)])
def decide(incident_id: int, body: Decision, request: Request):
    state = request.app.state
    with Session(state.engine) as session, session.begin():
        before = session.execute(incidents_query().where(Incident.id == incident_id)).one_or_none()
        if before is None:
            raise HTTPException(404, "Incident not found.")
        case_id = before[2]
        if body.notify_owner and (body.status != "confirmed" or case_id is None):
            raise HTTPException(422, "Owner email requires a confirmed missing-vehicle match.")
        case = session.scalar(select(MissingCase).where(MissingCase.id == case_id).with_for_update()) if case_id else None
        if case and case.closed_at is not None and body.status == "confirmed" and before[0].status == "pending":
            raise HTTPException(409, "This case is closed.")
        updated = session.scalar(update(Incident).where(Incident.id == incident_id, Incident.status == "pending")
                                 .values(status=body.status, reviewer=request.state.actor, reviewed_at=func.now(),
                                         decision_reason=body.reason).returning(Incident.id))
        row = session.execute(incidents_query().where(Incident.id == incident_id).execution_options(populate_existing=True)).one()
        prior = row[0]
        if updated is None and (prior.status, prior.reviewer, prior.decision_reason) != (
                body.status, request.state.actor, body.reason):
            raise HTTPException(409, "This incident has already been reviewed.")
        if body.notify_owner:
            if updated is None and row[-1] is None:
                raise HTTPException(409, "Use Notify owner in the case for this existing confirmation.")
            if updated is not None:
                notification_request(session, case, row[3], request.state.actor)
                row = session.execute(incidents_query().where(Incident.id == incident_id)).one()
        return private_json(incident_data(*row))


class Correction(BaseModel):
    plate: Annotated[str, StringConstraints(min_length=1, max_length=32)]
    reason: Reason
    previous_id: int | None


def correction_history(session, sighting_id):
    rows = session.execute(text("""
        SELECT id, original, corrected, reason, reviewer, corrected_at
        FROM traxis.plate_corrections WHERE sighting_id=:id ORDER BY id DESC
    """), {"id": sighting_id}).mappings()
    return [dict(row, corrected_at=row.corrected_at.isoformat()) for row in rows]


@router.get("/sightings/{sighting_id}/corrections", dependencies=[Depends(can_review)])
def corrections(sighting_id: int, request: Request):
    with Session(request.app.state.engine) as session:
        return private_json(correction_history(session, sighting_id))


@router.post("/sightings/{sighting_id}/corrections", dependencies=[Depends(can_review)])
def correct_plate(sighting_id: int, body: Correction, request: Request):
    key = plate_key(body.plate)
    if not key:
        raise HTTPException(422, "Check the plate format.")
    with Session(request.app.state.engine) as session, session.begin():
        row = session.get(Sighting, sighting_id, with_for_update=True)
        if row is None:
            raise HTTPException(404, "Sighting not found.")
        history = correction_history(session, sighting_id)
        latest = history[0] if history else {}
        if latest.get("id") != body.previous_id:
            raise HTTPException(409, "Another reviewer updated the plate. Reload corrections.")
        if latest.get("corrected", row.plate_key) == key:
            raise HTTPException(422, "Enter a different plate.")
        session.execute(text("""
            INSERT INTO traxis.plate_corrections (sighting_id, original, corrected, reason, reviewer)
            VALUES (:id, :original, :corrected, :reason, :reviewer)
        """), dict(id=sighting_id, original=row.raw_ocr, corrected=key,
                   reason=body.reason, reviewer=request.state.actor))
        return private_json(correction_history(session, sighting_id), 201)
