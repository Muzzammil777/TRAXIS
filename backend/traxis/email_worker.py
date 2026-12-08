"""Process persisted email attempts through Resend's HTTPS API."""

import asyncio
from dataclasses import dataclass
from datetime import timedelta
import logging
from urllib.parse import quote
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from .config import ConfigError, setting
from .db import EmailAttempt, MissingCase, Notification, Sighting
from .notifications import case_lock, now


logger = logging.getLogger(__name__)
RECONCILE_WINDOW = timedelta(hours=23)
RECONCILE_DELAY = timedelta(seconds=30)
POLL_DELAY = timedelta(seconds=20)


@dataclass(frozen=True)
class ProviderResult:
    status: str
    detail: str
    provider_id: str | None = None


class Resend:
    def __init__(self, key, sender, contact, zone, transport=None):
        self.sender = sender
        self.contact = contact
        self.zone = zone
        self.client = httpx.Client(base_url="https://api.resend.com", timeout=8, transport=transport,
                                   headers={"Authorization": f"Bearer {key}"})

    def payload(self, recipient, case_id, observed_at):
        local_time = observed_at.astimezone(self.zone).isoformat(timespec="seconds")
        return {
            "from": self.sender, "to": [recipient], "subject": f"Confirmed TRAXIS sighting for case #{case_id}",
            "text": (f"A control-room operator confirmed a vehicle sighting for TRAXIS case #{case_id}.\n\n"
                     f"Observation time: {local_time} ({self.zone.key})\n"
                     f"Control-room contact: {self.contact}\n"),
        }

    def send(self, key, payload, reconciling):
        try:
            reply = self.client.post("/emails", headers={"Idempotency-Key": key}, json=payload)
            if reply.is_success:
                identifier = reply.json().get("id")
                if isinstance(identifier, str) and identifier:
                    return ProviderResult("submitted", "Provider accepted the email.", identifier)
            # A rejection only proves failure when there is no earlier uncertain submission.
            if not reconciling and reply.status_code in {400, 401, 403, 404, 413, 422, 429}:
                return ProviderResult("failed", f"Provider rejected the send (HTTP {reply.status_code}).")
        except (httpx.RequestError, ValueError, AttributeError):
            pass
        return ProviderResult("uncertain", "Provider outcome unknown. Checking with the same request key.")

    def delivery(self, identifier):
        try:
            reply = self.client.get(f"/emails/{quote(identifier, safe='')}")
            reply.raise_for_status()
            result = reply.json()
            if result.get("id") == identifier:
                event = result.get("last_event")
                if event == "delivered":
                    return ProviderResult("delivered", "Provider reported delivery to the recipient's mail server.")
                if event in {"bounced", "failed", "suppressed", "canceled"}:
                    return ProviderResult("failed", f"Provider reported {event}.")
        except (httpx.HTTPError, ValueError, AttributeError):
            return ProviderResult("submitted", "Provider accepted the email. Delivery status is temporarily unavailable.")
        return ProviderResult("submitted", "Provider accepted the email. Awaiting delivery evidence.")


def configured_provider():
    try:
        key = setting("TRAXIS_RESEND_API_KEY")
        sender = setting("TRAXIS_EMAIL_FROM")
        contact = setting("TRAXIS_CONTROL_ROOM_CONTACT")
    except ConfigError:
        return None
    try:
        zone = ZoneInfo(setting("TRAXIS_OBSERVATION_TIME_ZONE"))
    except ConfigError:
        zone = ZoneInfo("UTC")
    except ZoneInfoNotFoundError:
        raise ConfigError("TRAXIS_OBSERVATION_TIME_ZONE") from None
    return Resend(key, sender, contact, zone)


def due_attempts(engine):
    with Session(engine) as session:
        return session.execute(select(EmailAttempt.id, Notification.case_id)
            .join(Notification, Notification.id == EmailAttempt.notification_id)
            .where(EmailAttempt.next_check_at <= now())
            .order_by(EmailAttempt.next_check_at, EmailAttempt.id).limit(12)).all()


def prepare_attempt(session, attempt_id, provider):
    attempt = session.get(EmailAttempt, attempt_id)
    timestamp = now()
    if attempt is None or attempt.next_check_at is None or attempt.next_check_at > timestamp:
        return None
    if attempt.status == "submitted":
        return ("poll", attempt.provider_id)
    if attempt.status not in {"pending", "uncertain"}:
        return None

    notice = session.get(Notification, attempt.notification_id)
    case = session.get(MissingCase, notice.case_id)
    reconciling = attempt.status == "uncertain"
    if case.closed_at is not None or case.email_verified_at is None or case.owner_email != attempt.recipient:
        if not reconciling:
            attempt.status = "suppressed"
        attempt.detail = ("Further contact stopped. The provider may already have accepted the email." if reconciling
                          else "Send suppressed because the case closed or the address is no longer verified.")
        attempt.next_check_at = None
        attempt.updated_at = timestamp
        return None
    if reconciling and timestamp - attempt.started_at >= RECONCILE_WINDOW:
        attempt.detail = "Provider outcome unknown. Check the provider dashboard before taking any further action."
        attempt.next_check_at = None
        attempt.updated_at = timestamp
        return None
    if not reconciling:
        observed = session.get(Sighting, notice.sighting_id).observed_at
        attempt.payload = provider.payload(attempt.recipient, notice.case_id, observed)
        attempt.started_at = timestamp
    # Commit before the network call. A crash at any point leaves a recoverable provider key and identical payload.
    attempt.status = "uncertain"
    attempt.detail = "Waiting for the provider's submission result."
    attempt.next_check_at = timestamp + RECONCILE_DELAY
    attempt.updated_at = timestamp
    return ("send", attempt.provider_key, attempt.payload, reconciling)


def record_result(session, attempt_id, result):
    attempt = session.get(EmailAttempt, attempt_id)
    timestamp = now()
    attempt.status = result.status
    attempt.detail = result.detail
    attempt.updated_at = timestamp
    if result.provider_id:
        attempt.provider_id = result.provider_id
    attempt.next_check_at = None
    if result.status == "submitted":
        attempt.next_check_at = timestamp + POLL_DELAY
    elif result.status == "uncertain":
        attempt.next_check_at = timestamp + RECONCILE_DELAY
    elif result.status == "delivered":
        attempt.delivered_at = timestamp


def process_attempt(engine, provider, attempt_id, case_id):
    # Same gate as closure and email edits. The database transaction ends before each HTTPS call.
    with engine.connect() as connection:
        locked = connection.scalar(select(func.pg_try_advisory_lock(case_lock(case_id))))
        connection.commit()
        if not locked:
            return
        try:
            with Session(connection) as session, session.begin():
                work = prepare_attempt(session, attempt_id, provider)
            if work is None:
                return
            result = provider.send(*work[1:]) if work[0] == "send" else provider.delivery(work[1])
            with Session(connection) as session, session.begin():
                record_result(session, attempt_id, result)
        finally:
            try:
                connection.execute(select(func.pg_advisory_unlock(case_lock(case_id))))
                connection.commit()
            except SQLAlchemyError:
                connection.invalidate()


def process_ready(engine, provider, stop=None):
    for attempt_id, case_id in due_attempts(engine):
        if stop is not None and stop.is_set():
            return
        process_attempt(engine, provider, attempt_id, case_id)


async def run_email_worker(engine, provider, stop):
    while not stop.is_set():
        try:
            await asyncio.to_thread(process_ready, engine, provider, stop)
        except SQLAlchemyError:
            logger.warning("Email queue temporarily unavailable.")
        if not stop.is_set():
            await asyncio.sleep(2)
