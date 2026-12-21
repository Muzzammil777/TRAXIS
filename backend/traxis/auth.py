from hashlib import sha256
from hmac import compare_digest
import logging
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool


Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))]


def session_digest(token):
    return sha256(token.encode()).hexdigest()


def audit_access(request, actor, role):
    """Record access before returning protected data. Never store bodies, URLs or query values."""
    route = request.scope["route"].path
    sensitive_read = (role == "case" or "/evidence/" in route or route.endswith("/corrections")
                      or (route == "/api/sightings" and "plate" in request.query_params))
    if role == "ingest" or request.method == "GET" and not sensitive_read:
        return
    identifier = next((value for key, value in request.path_params.items() if key.endswith("_id")), "")
    resource = int(identifier) if identifier.isascii() and identifier.isdigit() and len(identifier) < 19 else None
    with request.app.state.engine.begin() as db:
        request.state.audit_id = db.scalar(text("""
            INSERT INTO traxis.access_events(actor,action,resource_id)
            VALUES (:actor,:action,:resource) RETURNING id
        """), dict(actor=actor, action=f"{request.method} {route}", resource=resource))


async def complete_audit(request, call_next):
    response = await call_next(request)
    audit_id = getattr(request.state, "audit_id", None)
    if audit_id is not None:
        def record():
            with request.app.state.engine.begin() as db:
                db.execute(text("UPDATE traxis.access_events SET http_status=:status WHERE id=:id"),
                           dict(status=response.status_code, id=audit_id))
        try:
            await run_in_threadpool(record)
        except SQLAlchemyError:
            # Keep the authorized attempt. Do not invite a duplicate write after a committed action.
            logging.error("Could not record outcome for access event %s", audit_id)
    return response


def authorize(role):
    def check(request: Request, credentials: Credentials):
        state = request.app.state
        expected = state.tokens.get(role)
        supplied = credentials.credentials if credentials else ""
        if expected and compare_digest(supplied.encode(), expected.encode()):
            request.state.actor = {"review": state.reviewer, "case": state.case_staff}.get(role) or role
            audit_access(request, f"legacy:{role}", role)
            return
        if role != "ingest" and state.auth_mode != "legacy" and supplied.startswith("trs_"):
            with state.engine.connect() as db:
                member = db.execute(text("""
                    SELECT user_id,display_name,roles FROM traxis.staff_sessions
                    JOIN traxis.staff_members USING(user_id)
                    WHERE digest=:digest AND expires_at > now() AND enabled
                """), {"digest": session_digest(supplied)}).first()
            if member:
                if role not in member.roles:
                    raise HTTPException(403, "Your account lacks this permission.")
                request.state.actor = member.display_name
                request.state.actor_id = member.user_id
                audit_access(request, str(member.user_id), role)
                return
        raise HTTPException(401, "Invalid access token.", headers={"WWW-Authenticate": "Bearer"})
    return check


can_ingest = authorize("ingest")
can_view = authorize("view")
can_admin = authorize("admin")
can_manage_cases = authorize("case")
can_review = authorize("review")
