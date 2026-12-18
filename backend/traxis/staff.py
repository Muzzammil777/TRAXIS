"""Invite-only staff sign-in. Supabase verifies identity, TRAXIS grants permissions."""
import argparse
import secrets
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
import httpx
from pydantic import BaseModel, EmailStr, Field, SecretStr, ValidationError
from sqlalchemy import text

from .auth import Credentials, can_view, session_digest
from .config import db_engine
from .review import private_json

router = APIRouter(prefix="/api/staff")


class SignIn(BaseModel):
    email: EmailStr
    password: SecretStr = Field(min_length=1, max_length=1024)


def authenticate(state, body):
    try:
        result = httpx.post(f"{state.auth_url}/auth/v1/token", params={"grant_type": "password"},
                            headers={"apikey": state.publishable_key},
                            json={"email": str(body.email), "password": body.password.get_secret_value()},
                            timeout=10)
        if result.status_code in (400, 401, 403):
            raise HTTPException(401, "Invalid staff sign-in.")
        if result.status_code == 429:
            raise HTTPException(429, "Please wait before signing in again.")
        result.raise_for_status()
        data = result.json()
        return UUID(data["user"]["id"]), min(3600, int(data["expires_in"]))
    except (httpx.HTTPError, TypeError, KeyError, AttributeError, ValueError):
        raise HTTPException(503, "Staff sign-in is unavailable.") from None


async def credentials(request: Request):
    # Avoid including malformed sign-in input in validation responses.
    if request.app.state.auth_mode == "legacy":
        raise HTTPException(404, "Staff sign-in is disabled.")
    request.app.state.login_rate.check(request.client.host if request.client else "unknown")
    payload = bytearray()
    async for part in request.stream():
        if len(payload) + len(part) > 8192:
            raise HTTPException(413, "Sign-in request is too large.")
        payload.extend(part)
    try:
        return SignIn.model_validate_json(payload)
    except ValidationError:
        raise HTTPException(422, "Check your staff email and password.") from None


@router.post("/login")
def login(request: Request, body: SignIn = Depends(credentials)):
    user_id, seconds = authenticate(request.app.state, body)
    if seconds <= 0:
        raise HTTPException(401, "Invalid staff sign-in.")
    token = "trs_" + secrets.token_urlsafe(32)
    with request.app.state.engine.begin() as db:
        member = db.execute(text("""
            SELECT display_name, roles FROM traxis.staff_members
            WHERE user_id=:id AND enabled FOR UPDATE
        """), {"id": user_id}).first()
        if not member:
            raise HTTPException(401, "Invalid staff sign-in.")
        db.execute(text("DELETE FROM traxis.staff_sessions WHERE expires_at <= now()"))
        db.execute(text("""
            INSERT INTO traxis.staff_sessions (digest, user_id, expires_at)
            VALUES (:digest, :id, now() + make_interval(secs => :seconds))
        """), dict(digest=session_digest(token), id=user_id, seconds=seconds))
        db.execute(text("""
            INSERT INTO traxis.access_events(actor,action,http_status) VALUES (:actor,'Staff sign-in',200)
        """), {"actor": str(user_id)})
    return private_json({"token": token, "name": member.display_name, "roles": member.roles, "expires_in": seconds})


@router.post("/logout", dependencies=[Depends(can_view)], status_code=204)
def logout(request: Request, credentials: Credentials):
    with request.app.state.engine.begin() as db:
        db.execute(text("DELETE FROM traxis.staff_sessions WHERE digest=:digest"),
                   {"digest": session_digest(credentials.credentials)})
    return Response(status_code=204)


def provision(engine, user_id, name, roles):
    """Run only by a trusted database administrator. Replacing grants invalidates sessions."""
    with engine.begin() as db:
        if name:
            db.execute(text("""
                INSERT INTO traxis.staff_members (user_id,display_name,roles) VALUES (:id,:name,:roles)
                ON CONFLICT (user_id) DO UPDATE
                SET display_name=excluded.display_name, roles=excluded.roles, enabled=true
            """), dict(id=user_id, name=name, roles=sorted(set(roles) | {"view"})))
        else:
            result = db.execute(text("UPDATE traxis.staff_members SET enabled=false WHERE user_id=:id"), {"id": user_id})
            if not result.rowcount:
                raise ValueError("Staff member was not provisioned.")
        db.execute(text("DELETE FROM traxis.staff_sessions WHERE user_id=:id"), {"id": user_id})
        db.execute(text("""
            INSERT INTO traxis.access_events(actor,action) VALUES (current_user,:action)
        """), {"action": f"Set permissions for {user_id} to " + (",".join(sorted(set(roles) | {"view"})) if name else "disabled")})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("user_id", type=UUID, help="Supabase Auth user UUID")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--disable", action="store_true")
    group.add_argument("--name", type=str.strip)
    parser.add_argument("--grant", choices=["review", "case", "admin"], action="append", default=[])
    args = parser.parse_args()
    if args.disable and args.grant or not args.disable and not (args.name and len(args.name) <= 80):
        parser.error("Use a staff name of 1–80 characters with optional grants, or --disable alone.")
    provision(db_engine(), args.user_id, args.name, args.grant)
    print("Staff permissions updated. Previous sessions revoked.")
