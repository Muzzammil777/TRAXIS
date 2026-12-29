"""Opt-in phone intake. Never grant the laptop ingest role to a device."""
import re
from dataclasses import dataclass, field
from hmac import compare_digest

from fastapi import HTTPException, Request
from sqlalchemy import text

from .auth import Credentials, session_digest


@dataclass(frozen=True)
class Phone:
    camera_id: int
    revision: int
    digest: str = field(repr=False)


def authorize_phone(request: Request, camera_id: int, credentials: Credentials):
    state = request.app.state
    if not getattr(state, "edge_enabled", False):
        raise HTTPException(404, "Not found.")
    token = credentials.credentials if credentials else ""
    if (not re.fullmatch(r"edge_[0-9a-f]{64}", token)
            or len(request.headers.getlist("authorization")) != 1
            or any(compare_digest(token.encode(), value.encode()) for value in state.tokens.values())):
        raise HTTPException(401, "Invalid device credential.", headers={"WWW-Authenticate": "Bearer"})
    if not 0 < camera_id < 2**63:
        raise HTTPException(403, "Camera access denied.")
    digest = session_digest(token)
    with state.engine.connect() as db:
        row = db.execute(text("""
            SELECT c.id, c.name, c.mode, c.sample_hz, c.revision
            FROM traxis.cameras c JOIN traxis.edge_credentials k ON k.camera_id=c.id
            WHERE c.id=:camera AND k.digest=:digest AND c.source_type='phone' AND c.deleted_at IS NULL
        """), {"camera": camera_id, "digest": digest}).mappings().first()
    if row is None:
        raise HTTPException(403, "Camera access denied.")
    if request.method == "GET":
        return dict(row)
    if row.mode != "running" or request.headers.getlist("x-camera-revision") != [str(row.revision)]:
        raise HTTPException(409, "Refresh the camera configuration.")
    return Phone(camera_id, row.revision, digest)


def check_phone(session, phone):
    # Repeat under a row lock in the final transaction to catch revocation or
    # reassignment while the request body or evidence was in flight.
    valid = session.scalar(text("""
        SELECT c.id FROM traxis.cameras c JOIN traxis.edge_credentials k ON k.camera_id=c.id
        WHERE c.id=:camera AND k.digest=:digest AND c.source_type='phone'
          AND c.deleted_at IS NULL AND c.mode='running' AND c.revision=:revision
        FOR SHARE OF c, k
    """), {"camera": phone.camera_id, "revision": phone.revision, "digest": phone.digest})
    if valid is None:
        raise HTTPException(403, "Camera access denied.")
