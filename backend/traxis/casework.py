"""Case diary, review assignments, and the staff shift briefing."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .auth import can_manage_cases, can_review
from .config import review_minutes
from .db import Incident, MissingCase
from .investigations import Identifier
from .review import Reason, private_json

router = APIRouter(prefix="/api")
CASE = [Depends(can_manage_cases)]
REVIEW = [Depends(can_review)]


class Note(BaseModel):
    note: Reason


class CaseNote(Note):
    sighting_id: Identifier | None = None


class Assignee(BaseModel):
    user_id: UUID | None


def dated(rows, field):
    return [dict(row, **{field: getattr(row, field).isoformat()}) for row in rows]


@router.get("/cases/{case_id}/activity", dependencies=CASE)
def case_activity(case_id: Identifier, request: Request):
    with Session(request.app.state.engine) as session:
        case = session.get(MissingCase, case_id)
        if not case:
            raise HTTPException(404, "Case not found.")
        rows = session.execute(text("""
            SELECT event_id,kind,occurred_at,actor,detail,sighting_id FROM (
                SELECT id AS event_id, 'note' AS kind, written_at AS occurred_at, actor,note AS detail,sighting_id
                FROM traxis.case_notes WHERE case_id=:case
                UNION ALL
                SELECT incident.id,'decision',incident.reviewed_at,incident.reviewer,
                       incident.status || ' · ' || incident.decision_reason,incident.sighting_id
                FROM traxis.incidents incident JOIN traxis.watchlist_entries watch ON watch.id=incident.watchlist_id
                WHERE watch.case_id=:case AND incident.reviewed_at IS NOT NULL
                UNION ALL
                SELECT event.id,'assignment',event.assigned_at,event.actor,
                       coalesce(member.display_name,'Unassigned'),incident.sighting_id
                FROM traxis.incident_assignments event JOIN traxis.incidents incident ON incident.id=event.incident_id
                JOIN traxis.watchlist_entries watch ON watch.id=incident.watchlist_id
                LEFT JOIN traxis.staff_members member ON member.user_id=event.assignee WHERE watch.case_id=:case
                UNION ALL
                SELECT sighting.id,'observation',sighting.observed_at,NULL,sighting.camera,sighting.id
                FROM traxis.incidents incident JOIN traxis.watchlist_entries watch ON watch.id=incident.watchlist_id
                JOIN traxis.sightings sighting ON sighting.id=incident.sighting_id
                WHERE watch.case_id=:case AND incident.status='confirmed' AND sighting.observed_at IS NOT NULL
                UNION ALL
                SELECT notice.id,'owner update',notice.requested_at,notice.requested_by,
                       'Owner update requested',notice.sighting_id
                FROM traxis.notifications notice WHERE notice.case_id=:case
                UNION ALL
                SELECT id,'report',reported_at,NULL,'Missing vehicle reported',NULL
                FROM traxis.missing_cases WHERE id=:case
                UNION ALL
                SELECT id,'recovery',closed_at,closed_by,recovery_reason,NULL
                FROM traxis.missing_cases WHERE id=:case AND closed_at IS NOT NULL
            ) activity ORDER BY occurred_at DESC,event_id DESC,kind LIMIT 100
        """), {"case": case_id}).mappings()
        return private_json(dated(rows, "occurred_at"))


@router.get("/cases/{case_id}/confirmed-evidence/{sighting_id}", dependencies=CASE)
def confirmed_evidence(case_id: Identifier, sighting_id: Identifier, request: Request):
    with Session(request.app.state.engine) as session:
        path = session.scalar(text("""
            SELECT sighting.vehicle_path FROM traxis.sightings sighting
            WHERE sighting.id=:sighting AND EXISTS (
                SELECT 1 FROM traxis.incidents incident
                JOIN traxis.watchlist_entries watch ON watch.id=incident.watchlist_id
                WHERE incident.sighting_id=sighting.id AND watch.case_id=:case AND incident.status='confirmed'
            )
        """), {"case": case_id, "sighting": sighting_id})
    if not path:
        raise HTTPException(404, "Confirmed vehicle evidence was not found for this case.")
    image = request.app.state.store.download(path)
    return Response(image, media_type="image/jpeg",
                    headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.post("/cases/{case_id}/notes", dependencies=CASE)
def add_case_note(case_id: Identifier, body: CaseNote, request: Request):
    with Session(request.app.state.engine) as session, session.begin():
        case = session.get(MissingCase, case_id, with_for_update=True)
        if not case:
            raise HTTPException(404, "Case not found.")
        if case.closed_at is not None:
            raise HTTPException(409, "The case is closed.")
        if body.sighting_id is not None and not session.scalar(text("""
            SELECT EXISTS (
                SELECT 1 FROM traxis.incidents incident JOIN traxis.watchlist_entries watch ON watch.id=incident.watchlist_id
                WHERE watch.case_id=:case AND incident.sighting_id=:sighting
            )
        """), {"case": case_id, "sighting": body.sighting_id}):
            raise HTTPException(422, "Select evidence that belongs to this case.")
        identifier = session.scalar(text("""
            INSERT INTO traxis.case_notes(case_id,sighting_id,note,actor)
            VALUES (:case,:sighting,:note,:actor) RETURNING id
        """), {"case": case_id, "sighting": body.sighting_id, "note": body.note, "actor": request.state.actor})
    return private_json({"id": identifier}, 201)


@router.get("/incidents/{incident_id}/assignment", dependencies=REVIEW)
def incident_assignment(incident_id: Identifier, request: Request):
    with Session(request.app.state.engine) as session:
        members = list(session.execute(text("""
            SELECT user_id,display_name FROM traxis.staff_members WHERE enabled AND 'review'=ANY(roles)
            ORDER BY display_name
        """)).mappings())
        latest = session.execute(text("""
            SELECT assignment.assignee,member.display_name
            FROM traxis.incident_assignments assignment LEFT JOIN traxis.staff_members member ON member.user_id=assignment.assignee
            WHERE incident_id=:incident ORDER BY assignment.id DESC LIMIT 1
        """), {"incident": incident_id}).one_or_none()
    return private_json({"assignee": str(latest.assignee) if latest and latest.assignee else None,
                         "name": latest.display_name if latest else None,
                         "reviewers": [{"id": str(row.user_id), "name": row.display_name} for row in members]})


@router.post("/incidents/{incident_id}/assignment", dependencies=REVIEW)
def assign(incident_id: Identifier, body: Assignee, request: Request):
    with Session(request.app.state.engine) as session, session.begin():
        incident = session.scalar(select(Incident).where(Incident.id == incident_id).with_for_update())
        if incident is None:
            raise HTTPException(404, "Incident not found.")
        if incident.status != "pending":
            raise HTTPException(409, "This incident was already reviewed.")
        if body.user_id is not None and not session.scalar(text("""
            SELECT enabled AND 'review'=ANY(roles) FROM traxis.staff_members WHERE user_id=:id
        """), {"id": body.user_id}):
            raise HTTPException(422, "Choose an active reviewer.")
        previous = session.execute(text("""
            SELECT assignee FROM traxis.incident_assignments WHERE incident_id=:incident ORDER BY id DESC LIMIT 1
        """), {"incident": incident_id}).one_or_none()
        if previous is None or previous.assignee != body.user_id:
            session.execute(text("""
                INSERT INTO traxis.incident_assignments(incident_id,assignee,actor) VALUES (:incident,:assignee,:actor)
            """), {"incident": incident_id, "assignee": body.user_id, "actor": request.state.actor})
    return private_json({"saved": True})


@router.get("/shift-handover", dependencies=CASE)
def shift_handover(request: Request):
    limit = review_minutes()
    with Session(request.app.state.engine) as session:
        rows = session.execute(text("""
            SELECT missing.id AS case_id,missing.reported_at,count(incident.id) FILTER (WHERE incident.status='pending') AS pending,
              count(incident.id) FILTER (
                WHERE incident.status='pending' AND sighting.created_at<=now()-make_interval(mins=>:limit)
              ) AS overdue
            FROM traxis.missing_cases missing LEFT JOIN traxis.watchlist_entries watch ON watch.case_id=missing.id
            LEFT JOIN traxis.incidents incident ON incident.watchlist_id=watch.id
            LEFT JOIN traxis.sightings sighting ON sighting.id=incident.sighting_id
            WHERE missing.closed_at IS NULL GROUP BY missing.id ORDER BY overdue DESC,missing.reported_at LIMIT 50
        """), {"limit": limit}).mappings()
        open_cases = dated(rows, "reported_at")
        notes = session.execute(text("""
            SELECT id,note,actor,recorded_at FROM traxis.shift_handovers ORDER BY id DESC LIMIT 20
        """)).mappings()
        return private_json({"sla_minutes": limit, "cases": open_cases, "notes": dated(notes, "recorded_at")})


@router.post("/shift-handover", dependencies=CASE)
def save_shift_handover(body: Note, request: Request):
    with Session(request.app.state.engine) as session, session.begin():
        identifier = session.scalar(text("""
            INSERT INTO traxis.shift_handovers(note,actor) VALUES (:note,:actor) RETURNING id
        """), {"note": body.note, "actor": request.state.actor})
    return private_json({"id": identifier}, 201)
