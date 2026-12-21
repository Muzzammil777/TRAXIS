"""Verify a reporter's contact before sharing limited complaint updates."""

from hashlib import sha256
from hmac import compare_digest, digest
from secrets import randbelow, token_urlsafe
from typing import Literal
from uuid import UUID

from email_validator import EmailNotValidError, validate_email
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import text

from .auth import Credentials, can_manage_cases
from .config import ConfigError, setting
from .investigations import Identifier
from .review import Reason, private_json

router = APIRouter(prefix="/api/citizen")
STAFF = [Depends(can_manage_cases)]


class ContactRequest(BaseModel):
    receipt: UUID
    email: str = Field(min_length=1, max_length=254)


class CodeRequest(BaseModel):
    receipt: UUID
    code: str = Field(pattern=r"^[0-9]{6}$")


class VerifiedContact(BaseModel):
    contact_verified: Literal[True]


class Update(BaseModel):
    kind: Literal["more_information", "withdrawal_requested", "recovery_requested"]
    note: Reason


def configured_secret():
    try:
        key = setting("TRAXIS_CITIZEN_CODE_SECRET")
    except ConfigError:
        return None
    if len(key) < 32:
        raise ConfigError("TRAXIS_CITIZEN_CODE_SECRET requires at least 32 characters.")
    return key.encode("utf-8")


def require_portal(request):
    key = request.app.state.citizen_code_secret
    if key is None:
        raise HTTPException(404, "Online report tracking is unavailable. Contact case staff.")
    return key


def rate_check(request, limiter):
    limiter.check(request.client.host if request.client else "unknown")


def verifier(key, receipt, code):
    return digest(key, receipt.bytes + code.encode("ascii"), "sha256").hex()


def email_key(value):
    try:
        return validate_email(value.strip(), check_deliverability=False).normalized.casefold()
    except EmailNotValidError:
        return None


def issue_code(db, key, report):
    code = f"{randbelow(1_000_000):06d}"
    db.execute(text("""
        INSERT INTO traxis.citizen_challenges(report_id,code_digest,expires_at)
        VALUES(:id,:digest,now()+interval '10 minutes')
        ON CONFLICT(report_id) DO UPDATE SET code_digest=excluded.code_digest,expires_at=excluded.expires_at,attempts=0
    """), {"id": report.id, "digest": verifier(key, report.receipt, code)})
    db.execute(text("DELETE FROM traxis.citizen_sessions WHERE expires_at<=now()"))
    return code


@router.get("/availability")
def availability(request: Request):
    state = request.app.state
    return private_json({"enabled": state.citizen_code_secret is not None, "email": bool(state.citizen_mail_provider)})


@router.post("/verification/email", status_code=202)
def email_code(request: Request, body: ContactRequest):
    key = require_portal(request)
    state = request.app.state
    rate_check(request, state.citizen_code_rate)
    provider = state.citizen_mail_provider
    if provider is None:
        raise HTTPException(503, "Email verification is unavailable. Ask case staff for a code.")
    contact = email_key(body.email)
    with state.engine.begin() as db:
        report = db.execute(text("""
            SELECT id,receipt,owner_contact FROM traxis.citizen_reports WHERE receipt=:receipt FOR UPDATE
        """), {"receipt": body.receipt}).one_or_none()
        if not report or not contact or email_key(report.owner_contact) != contact:
            return private_json({"accepted": True}, 202)
        previous = db.scalar(text("""
            SELECT expires_at>now()+interval '9 minutes' FROM traxis.citizen_challenges WHERE report_id=:id
        """), {"id": report.id})
        if previous:
            return private_json({"accepted": True}, 202)
        code = issue_code(db, key, report)
    provider.send(f"traxis-citizen-{token_urlsafe(18)}", {
        "from": provider.sender, "to": [report.owner_contact.strip()], "subject": "TRAXIS report access code",
        "text": f"Your TRAXIS report access code is {code}. It expires in ten minutes.",
    }, False)
    return private_json({"accepted": True}, 202)


@router.post("/reports/{report_id}/access-code", dependencies=STAFF)
def staff_code(report_id: Identifier, body: VerifiedContact, request: Request):
    key = require_portal(request)
    with request.app.state.engine.begin() as db:
        row = db.execute(text("""
            SELECT id,receipt FROM traxis.citizen_reports WHERE id=:id FOR UPDATE
        """), {"id": report_id}).one_or_none()
        if not row:
            raise HTTPException(404, "Report not found.")
        code = issue_code(db, key, row)
    return private_json({"code": code, "expires_in_seconds": 600})


@router.post("/verification/confirm")
def confirm_code(request: Request, body: CodeRequest):
    state = request.app.state
    key = require_portal(request)
    rate_check(request, state.citizen_verify_rate)
    reference = verifier(key, body.receipt, body.code)
    grant = None
    with state.engine.begin() as db:
        challenge = db.execute(text("""
            SELECT challenge.report_id,challenge.code_digest FROM traxis.citizen_challenges challenge
            JOIN traxis.citizen_reports report ON report.id=challenge.report_id
            WHERE report.receipt=:receipt AND challenge.attempts<5 AND challenge.expires_at>now()
            FOR UPDATE OF challenge
        """), {"receipt": body.receipt}).one_or_none()
        if challenge:
            if compare_digest(reference, challenge.code_digest):
                grant = token_urlsafe(32)
                db.execute(text("DELETE FROM traxis.citizen_challenges WHERE report_id=:id"), {"id": challenge.report_id})
                db.execute(text("""
                    INSERT INTO traxis.citizen_sessions(digest,report_id,expires_at)
                    VALUES (:digest,:id,now()+interval '30 minutes')
                """), {"id": challenge.report_id, "digest": sha256(grant.encode()).hexdigest()})
            else:
                db.execute(text("UPDATE traxis.citizen_challenges SET attempts=attempts+1 WHERE report_id=:id"),
                           {"id": challenge.report_id})
    if grant is None:
        raise HTTPException(401, "The report reference or verification code is invalid or expired.")
    return private_json({"token": grant})


def verified_report(db, credentials):
    if not credentials:
        raise HTTPException(401, "Verify your contact first.")
    report = db.execute(text("""
        SELECT report.id,report.receipt,report.submitted_at,report.reviewed_at,report.case_id,missing.closed_at
        FROM traxis.citizen_sessions access JOIN traxis.citizen_reports report ON report.id=access.report_id
        LEFT JOIN traxis.missing_cases missing ON missing.id=report.case_id
        WHERE access.digest=:digest AND access.expires_at>now()
    """), {"digest": sha256(credentials.credentials.encode()).hexdigest()}).one_or_none()
    if not report:
        raise HTTPException(401, "Verify your contact again to view this report.")
    return report


@router.get("/status")
def status(request: Request, credentials: Credentials):
    require_portal(request)
    with request.app.state.engine.connect() as db:
        report = verified_report(db, credentials)
        updates = db.execute(text("""
            SELECT DISTINCT kind FROM traxis.citizen_updates WHERE report_id=:id ORDER BY kind
        """), {"id": report.id}).scalars().all()
    phase = ("received" if report.reviewed_at is None else "review_complete" if report.case_id is None
             else "case_closed" if report.closed_at else "case_open")
    return private_json({"receipt": str(report.receipt), "submitted_at": report.submitted_at.isoformat(),
                         "phase": phase, "updates": updates})


@router.post("/updates", status_code=201)
def submit_update(request: Request, body: Update, credentials: Credentials):
    require_portal(request)
    with request.app.state.engine.begin() as db:
        report = verified_report(db, credentials)
        db.execute(text("SELECT id FROM traxis.citizen_reports WHERE id=:id FOR UPDATE"), {"id": report.id})
        report = verified_report(db, credentials)
        if report.closed_at or report.reviewed_at and report.case_id is None:
            raise HTTPException(409, "This report is no longer accepting updates.")
        count = db.scalar(text("SELECT count(*) FROM traxis.citizen_updates WHERE report_id=:id"), {"id": report.id})
        if count >= 30:
            raise HTTPException(429, "Please contact case staff to provide another update.")
        duplicate = db.scalar(text("""
            SELECT id FROM traxis.citizen_updates WHERE report_id=:id AND kind=:kind AND note=:note
        """), {"id": report.id, "kind": body.kind, "note": body.note})
        if duplicate is None:
            db.execute(text("""
                INSERT INTO traxis.citizen_updates(report_id,kind,note) VALUES (:id,:kind,:note)
            """), {"id": report.id, "kind": body.kind, "note": body.note})
    return private_json({"received": True}, 201)


@router.delete("/status")
def sign_out(request: Request, credentials: Credentials):
    require_portal(request)
    if credentials:
        with request.app.state.engine.begin() as db:
            db.execute(text("DELETE FROM traxis.citizen_sessions WHERE digest=:digest"),
                       {"digest": sha256(credentials.credentials.encode()).hexdigest()})
    return private_json({"signed_out": True})


@router.get("/cases/{case_id}/updates", dependencies=STAFF)
def case_updates(case_id: Identifier, request: Request):
    with request.app.state.engine.connect() as db:
        rows = db.execute(text("""
            SELECT update.id,update.kind,update.note,update.submitted_at
            FROM traxis.citizen_updates update JOIN traxis.citizen_reports report ON report.id=update.report_id
            WHERE report.case_id=:id ORDER BY update.id DESC LIMIT 30
        """), {"id": case_id}).mappings()
        return private_json([dict(row, submitted_at=row.submitted_at.isoformat()) for row in rows])


@router.get("/reports/{report_id}/updates", dependencies=STAFF)
def report_updates(report_id: Identifier, request: Request):
    with request.app.state.engine.connect() as db:
        rows = db.execute(text("""
            SELECT id,kind,note,submitted_at FROM traxis.citizen_updates WHERE report_id=:id
            ORDER BY id DESC LIMIT 30
        """), {"id": report_id}).mappings()
        return private_json([dict(row, submitted_at=row.submitted_at.isoformat()) for row in rows])


@router.post("/attachments", status_code=201)
async def attach(request: Request, credentials: Credentials):
    from io import BytesIO
    from PIL import Image, ImageOps
    from starlette.concurrency import run_in_threadpool
    from starlette.datastructures import UploadFile

    require_portal(request)
    state = request.app.state
    with state.engine.connect() as db:
        verified_report(db, credentials)
    length = request.headers.get("content-length", "")
    if not length.isdecimal() or int(length) > 5 * 1024 * 1024 + 16384:
        raise HTTPException(413, "Select an image of at most 5 MiB.")
    async with request.form(max_files=1, max_fields=1, max_part_size=1024) as form:
        file = form.get("image")
        kind = form.get("kind")
        if not isinstance(file, UploadFile) or kind not in ("vehicle_photo", "document_scan"):
            raise HTTPException(422, "Select a vehicle photo or document scan.")
        payload = await file.read(5 * 1024 * 1024 + 1)
    if len(payload) > 5 * 1024 * 1024:
        raise HTTPException(413, "Select an image of at most 5 MiB.")

    def persist():
        try:
            with Image.open(BytesIO(payload), formats=("JPEG", "PNG", "WEBP")) as original:
                if original.width * original.height > 16_000_000:
                    raise ValueError("Image exceeds the pixel limit.")
                normalized = ImageOps.exif_transpose(original).convert("RGB")
                normalized.thumbnail((1600, 1600))
                buffer = BytesIO()
                normalized.save(buffer, "JPEG", quality=90)
        except (OSError, ValueError, Image.DecompressionBombError):
            raise HTTPException(422, "Select a supported image file.") from None
        clean = buffer.getvalue()
        key = sha256(clean).hexdigest()
        with state.engine.begin() as db:
            owner = verified_report(db, credentials)
            # Serialize attachment limits for the same report without blocking case approval.
            db.execute(text("SELECT pg_advisory_xact_lock(42412,hashint8(:id))"), {"id": owner.id})
            owner = verified_report(db, credentials)
            if owner.closed_at or owner.reviewed_at and owner.case_id is None:
                raise HTTPException(409, "This report is no longer accepting attachments.")
            params = {"id": owner.id, "kind": kind, "digest": key, "path": f"citizen/{owner.receipt}/{kind}/{key}.jpg"}
            if db.scalar(text("""
                SELECT id FROM traxis.citizen_attachments WHERE report_id=:id AND kind=:kind AND content_digest=:digest
            """), params):
                return
            count = db.scalar(text("SELECT count(*) FROM traxis.citizen_attachments WHERE report_id=:id"), params)
            if count >= 6:
                raise HTTPException(422, "This report already has six attachments. Contact case staff.")
            state.store.upload(params["path"], clean)
            db.execute(text("""
                INSERT INTO traxis.citizen_attachments(report_id,kind,object_path,content_digest)
                VALUES (:id,:kind,:path,:digest)
            """), params)

    await run_in_threadpool(persist)
    return private_json({"received": True}, 201)


def staff_report_assets(request, *, case_id=None, report_id=None):
    with request.app.state.engine.connect() as db:
        rows = db.execute(text("""
            SELECT photo.id,photo.kind,photo.uploaded_at
            FROM traxis.citizen_attachments photo JOIN traxis.citizen_reports report ON report.id=photo.report_id
            WHERE (report.case_id=:case OR report.id=:report) ORDER BY photo.id
        """), {"case": case_id, "report": report_id}).mappings()
        return private_json([dict(row, uploaded_at=row.uploaded_at.isoformat()) for row in rows])


@router.get("/reports/{report_id}/attachments", dependencies=STAFF)
def report_assets(report_id: Identifier, request: Request):
    return staff_report_assets(request, report_id=report_id)


@router.get("/cases/{case_id}/attachments", dependencies=STAFF)
def case_assets(case_id: Identifier, request: Request):
    return staff_report_assets(request, case_id=case_id)


@router.get("/attachments/{attachment_id}/evidence", dependencies=STAFF)
def get_attachment(attachment_id: Identifier, request: Request):
    from fastapi.responses import Response

    state = request.app.state
    with state.engine.connect() as db:
        path = db.scalar(text("SELECT object_path FROM traxis.citizen_attachments WHERE id=:id"), {"id": attachment_id})
    if path is None:
        raise HTTPException(404, "Attachment not found.")
    return Response(state.store.download(path), media_type="image/jpeg",
                    headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.post("/cases/{case_id}/access-code", dependencies=STAFF)
def case_code(case_id: Identifier, body: VerifiedContact, request: Request):
    key = require_portal(request)
    with request.app.state.engine.begin() as db:
        row = db.execute(text("""
            SELECT id,receipt FROM traxis.citizen_reports WHERE case_id=:id FOR UPDATE
        """), {"id": case_id}).one_or_none()
        if not row:
            raise HTTPException(404, "This case has no linked citizen report.")
        code = issue_code(db, key, row)
    return private_json({"code": code, "expires_in_seconds": 600})
