"""Read-only retention previews and explicit evidence holds. No deletion route."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from pydantic import BaseModel, StrictBool
from sqlalchemy import text

from .auth import can_admin
from .review import private_json

router = APIRouter(prefix="/api/admin", dependencies=[Depends(can_admin)])


@router.get("/audit")
def audit(request: Request):
    with request.app.state.engine.connect() as db:
        rows = db.execute(text("""
            SELECT id, actor, action, resource_id, occurred_at, http_status
            FROM traxis.access_events ORDER BY id DESC LIMIT 50
        """)).mappings()
        return private_json([dict(row, occurred_at=row.occurred_at.isoformat()) for row in rows])


@router.get("/retention")
def retention(request: Request):
    days = request.app.state.retention_days
    with request.app.state.engine.connect() as db:
        holds = db.scalars(text("""
            SELECT sighting_id FROM traxis.evidence_holds WHERE released_at IS NULL ORDER BY id DESC
        """)).all()
        counts = {}
        if days:
            counts = dict(db.execute(text("""
                WITH old AS (
                    SELECT s.id,
                        EXISTS (SELECT 1 FROM traxis.incidents i WHERE i.sighting_id=s.id)
                        OR EXISTS (SELECT 1 FROM traxis.notifications n WHERE n.sighting_id=s.id)
                        OR EXISTS (SELECT 1 FROM traxis.plate_corrections c WHERE c.sighting_id=s.id)
                        OR EXISTS (SELECT 1 FROM traxis.evidence_holds h
                                   WHERE h.sighting_id=s.id AND released_at IS NULL) AS protected
                    FROM traxis.sightings s WHERE s.created_at < now() - make_interval(days => :days)
                )
                SELECT count(*) FILTER (WHERE protected) AS protected,
                       count(*) FILTER (WHERE NOT protected) AS candidates,
                       (SELECT count(*) FROM traxis.citizen_reports
                        WHERE dismissal_reason IS NOT NULL AND case_id IS NULL
                        AND reviewed_at < now() - make_interval(days => :days)) AS dismissed
                FROM old
            """), {"days": days}).mappings().one())
    return private_json(dict(days=days, holds=holds, **counts))


class Hold(BaseModel):
    active: StrictBool


@router.post("/holds/{sighting_id}")
def hold(request: Request, sighting_id: Annotated[int, Path(gt=0, le=2**63 - 1)], body: Hold):
    values = {"id": sighting_id, "actor": request.state.actor}
    with request.app.state.engine.begin() as db:
        if not db.scalar(text("SELECT id FROM traxis.sightings WHERE id=:id FOR UPDATE"), values):
            raise HTTPException(404, "Sighting not found.")
        if body.active:
            db.execute(text("""
                INSERT INTO traxis.evidence_holds(sighting_id,placed_by) VALUES(:id,:actor)
                ON CONFLICT DO NOTHING
            """), values)
        else:
            db.execute(text("""
                UPDATE traxis.evidence_holds SET released_at=now(),released_by=:actor
                WHERE sighting_id=:id AND released_at IS NULL
            """), values)
    return private_json({"active": body.active})
