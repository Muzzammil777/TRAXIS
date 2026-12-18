from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import AwareDatetime, BaseModel, EmailStr
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .auth import can_manage_cases
from .db import EmailAttempt, MissingCase, Notification, WatchlistEntry
from .notifications import (confirmed_sighting, ensure_eligible, lock_case_sends, new_attempt,
                            notification_request, now, suppress_unsent)
from .review import Reason, private_json


router = APIRouter(prefix="/api", dependencies=[Depends(can_manage_cases)])


class Address(BaseModel):
    email: EmailStr


class Verification(Address):
    verified: Literal[True]


class Recovery(BaseModel):
    verified_at: AwareDatetime
    reason: Reason


class Retry(BaseModel):
    attempt_id: int


def get_locked_case(session, case_id):
    case = session.scalar(select(MissingCase).where(MissingCase.id == case_id).with_for_update())
    if case is None:
        raise HTTPException(404, "Case not found.")
    return case


def require_open(case):
    if case.closed_at is not None:
        raise HTTPException(409, "This case is closed.")


@router.post("/cases/{case_id}/owner-email")
def change_email(case_id: int, body: Address, request: Request):
    with Session(request.app.state.engine) as session, session.begin():
        lock_case_sends(session, case_id)
        case = get_locked_case(session, case_id)
        require_open(case)
        if case.owner_email != body.email:
            case.owner_email = body.email
            case.email_verified_at = case.email_verified_by = None
            suppress_unsent(session, case_id, "Owner email changed. The queued address is no longer verified.")
        return private_json({"email": case.owner_email, "verified": case.email_verified_at is not None})


@router.post("/cases/{case_id}/owner-email/verify")
def verify_email(case_id: int, body: Verification, request: Request):
    state = request.app.state
    with Session(state.engine) as session, session.begin():
        lock_case_sends(session, case_id)
        case = get_locked_case(session, case_id)
        require_open(case)
        if case.owner_email != body.email:
            raise HTTPException(409, "Save this email address before verifying it.")
        if case.email_verified_at is None:
            case.email_verified_at = now()
            case.email_verified_by = request.state.actor
        return private_json({"email": case.owner_email, "verified": True})


@router.post("/cases/{case_id}/sightings/{sighting_id}/notify")
def notify_owner(case_id: int, sighting_id: int, request: Request):
    state = request.app.state
    with Session(state.engine) as session, session.begin():
        case = get_locked_case(session, case_id)
        require_open(case)
        sighting = confirmed_sighting(session, case_id, sighting_id)
        identifier = notification_request(session, case, sighting, request.state.actor)
        return private_json({"notification_id": identifier}, 202)


@router.post("/cases/{case_id}/notifications/{notification_id}/retry")
def retry_email(case_id: int, notification_id: int, body: Retry, request: Request):
    state = request.app.state
    with Session(state.engine) as session, session.begin():
        lock_case_sends(session, case_id)
        case = get_locked_case(session, case_id)
        notice = session.scalar(select(Notification).where(Notification.id == notification_id,
                                                            Notification.case_id == case_id))
        if notice is None:
            raise HTTPException(404, "Notification not found.")
        sighting = confirmed_sighting(session, case_id, notice.sighting_id)
        ensure_eligible(case, sighting)
        attempt = session.scalar(select(EmailAttempt).where(EmailAttempt.notification_id == notice.id)
                                 .order_by(EmailAttempt.id.desc()).limit(1))
        if body.attempt_id != attempt.id:
            return private_json({"notification_id": notice.id, "attempt_id": attempt.id}, 202)
        if attempt.status not in {"failed", "suppressed"}:
            raise HTTPException(409, "Only a confirmed failure or suppressed email can be retried.")
        attempt = new_attempt(session, notice.id, case.owner_email, request.state.actor)
        return private_json({"notification_id": notice.id, "attempt_id": attempt.id}, 202)


@router.post("/cases/{case_id}/close")
def close_case(case_id: int, body: Recovery, request: Request):
    state = request.app.state
    with Session(state.engine) as session, session.begin():
        lock_case_sends(session, case_id)
        case = get_locked_case(session, case_id)
        if case.closed_at is not None:
            if (case.recovery_verified_at, case.recovery_reason) != (body.verified_at, body.reason):
                raise HTTPException(409, "This case is already closed.")
            return private_json({"closed_at": case.closed_at.isoformat()})
        timestamp = now()
        if body.verified_at > timestamp:
            raise HTTPException(422, "Recovery verification time cannot be in the future.")
        case.recovery_verified_at = body.verified_at
        case.recovery_reason = body.reason
        case.closed_by = request.state.actor
        case.closed_at = timestamp
        session.execute(update(WatchlistEntry).where(WatchlistEntry.case_id == case_id).values(retired_at=timestamp))
        suppress_unsent(session, case_id, "Case closed. Unsent owner email was suppressed.")
        return private_json({"closed_at": timestamp.isoformat()})
