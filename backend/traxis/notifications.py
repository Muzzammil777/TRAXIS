"""Transactional notification requests and case-level send coordination."""

from datetime import datetime, timezone
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert

from .db import EmailAttempt, Incident, Notification, Sighting, WatchlistEntry


def now():
    return datetime.now(timezone.utc)


def case_lock(case_id):
    # Reserve negative advisory lock keys for case operations.
    return -case_id


def lock_case_sends(session, case_id):
    session.execute(select(func.pg_advisory_xact_lock(case_lock(case_id))))


def ensure_eligible(case, sighting):
    if case.closed_at is not None:
        raise HTTPException(409, "This case is closed.")
    if not case.owner_email or case.email_verified_at is None:
        raise HTTPException(409, "Verified owner email needed.")
    if sighting.observed_at is None:
        raise HTTPException(409, "A verified observation time is needed for owner email.")


def confirmed_sighting(session, case_id, sighting_id):
    sighting = session.scalar(select(Sighting).join(Incident, Incident.sighting_id == Sighting.id)
                              .join(WatchlistEntry, WatchlistEntry.id == Incident.watchlist_id)
                              .where(Sighting.id == sighting_id, WatchlistEntry.case_id == case_id,
                                     Incident.status == "confirmed"))
    if sighting is None:
        raise HTTPException(409, "Select a confirmed sighting for this missing-vehicle case.")
    return sighting


def new_attempt(session, notification_id, recipient, actor):
    attempt = EmailAttempt(notification_id=notification_id, recipient=recipient, requested_by=actor,
                           provider_key=f"traxis-owner-{uuid4().hex}", next_check_at=now())
    session.add(attempt)
    session.flush()
    return attempt


def notification_request(session, case, sighting, actor):
    key = (Notification.case_id == case.id, Notification.sighting_id == sighting.id, Notification.channel == "email")
    existing = session.scalar(select(Notification.id).where(*key))
    if existing is not None:
        return existing
    ensure_eligible(case, sighting)
    identifier = session.scalar(insert(Notification).values(
        case_id=case.id, sighting_id=sighting.id, channel="email", requested_by=actor
    ).on_conflict_do_nothing(index_elements=[Notification.case_id, Notification.sighting_id, Notification.channel])
        .returning(Notification.id))
    if identifier is None:
        return session.scalar(select(Notification.id).where(*key))
    new_attempt(session, identifier, case.owner_email, actor)
    return identifier


def suppress_unsent(session, case_id, reason):
    notifications = select(Notification.id).where(Notification.case_id == case_id)
    session.execute(update(EmailAttempt).where(EmailAttempt.notification_id.in_(notifications),
                    EmailAttempt.status == "pending").values(
        status="suppressed", detail=reason, next_check_at=None, updated_at=func.now()))
    session.execute(update(EmailAttempt).where(EmailAttempt.notification_id.in_(notifications),
                    EmailAttempt.status == "uncertain").values(
        detail=f"{reason} The provider may already have accepted the message.",
        next_check_at=None, updated_at=func.now()))


def notification_history(session, case_id):
    rows = session.execute(
        select(Notification, EmailAttempt).join(EmailAttempt, EmailAttempt.notification_id == Notification.id)
        .where(Notification.case_id == case_id).order_by(Notification.id.desc(), EmailAttempt.id.desc())
    )
    items = {}
    for notice, attempt in rows:
        item = items.setdefault(notice.id, {"id": notice.id, "sighting_id": notice.sighting_id,
            "requested_by": notice.requested_by, "requested_at": notice.requested_at.isoformat(), "attempts": []})
        item["attempts"].append({
            "id": attempt.id, "recipient": attempt.recipient, "requested_by": attempt.requested_by,
            "status": "pending" if attempt.status == "uncertain" else attempt.status,
            "detail": attempt.detail, "updated_at": attempt.updated_at.isoformat(),
            "delivered_at": attempt.delivered_at.isoformat() if attempt.delivered_at else None,
            "provider_id": attempt.provider_id,
        })
    return list(items.values())
