"""Accept citizen reports and let case staff decide whether to open a case."""

from datetime import datetime, timedelta, timezone
from threading import Lock
from time import monotonic
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import UUID4, AwareDatetime, ValidationError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from .auth import can_manage_cases
from .db import CitizenReport
from .investigations import Window, create_investigation, lock_windows
from .observations import plate_key
from .operations import CaseVehicle, FormModel, ShortText, insert_case, private_json


router = APIRouter(prefix="/api/citizen-reports")
ReportId = Annotated[int, Path(gt=0, le=2**63 - 1)]
PAGE_SIZE = 50
MAX_REPORT_BYTES = 8192
CASE_FIELDS = tuple(CaseVehicle.model_fields)


class ReportInput(CaseVehicle):
    receipt: UUID4
    last_seen_at: AwareDatetime


class ApproveInput(FormModel):
    contact_verified: Literal[True]
    investigation: Window | None = None


class DismissInput(FormModel):
    reason: ShortText


class ReportRate:
    def __init__(self):
        self.lock = Lock()
        self.minute = -1
        self.requests = {}
        self.total = 0

    def check(self, client):
        minute = int(monotonic() // 60)
        with self.lock:
            if minute != self.minute:
                self.minute = minute
                self.requests.clear()
                self.total = 0
            count = self.requests.get(client, 0)
            if count >= 5 or self.total >= 100:
                raise HTTPException(429, "Please wait a minute before submitting again.", headers={"Retry-After": "60"})
            self.requests[client] = count + 1
            self.total += 1


async def report_input(request: Request):
    request.app.state.report_rate.check(request.client.host if request.client else "unknown")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_REPORT_BYTES:
            raise HTTPException(413, "Report is too large.")
        body.extend(chunk)
    try:
        report = ReportInput.model_validate_json(body)
    except ValidationError:
        raise HTTPException(422, "Check the plate, last-seen time, and all required contact and vehicle details.") from None
    if not plate_key(report.plate):
        raise HTTPException(422, "Enter a plate containing letters or numbers.")
    if report.last_seen_at > datetime.now(timezone.utc) + timedelta(minutes=5):
        raise HTTPException(422, "The last-seen time must be in the past.")
    return report


@router.post("")
def submit_report(request: Request, report: Annotated[ReportInput, Depends(report_input)]):
    with Session(request.app.state.engine) as session, session.begin():
        session.execute(insert(CitizenReport).values(**report.model_dump())
                        .on_conflict_do_nothing(index_elements=[CitizenReport.receipt]))
    return private_json({"receipt": str(report.receipt)}, 201)


@router.get("", dependencies=[Depends(can_manage_cases)])
def pending_reports(request: Request, before: Annotated[int | None, Query(gt=0, le=2**63 - 1)] = None):
    query = select(CitizenReport).where(CitizenReport.reviewed_at.is_(None))
    if before is not None:
        query = query.where(CitizenReport.id < before)
    with Session(request.app.state.engine) as session:
        rows = list(session.scalars(query.order_by(CitizenReport.id.desc()).limit(PAGE_SIZE + 1)))
        items = [{
            "id": row.id, "receipt": str(row.receipt), "plate": row.plate,
            "vehicle_description": row.vehicle_description, "last_seen_at": row.last_seen_at.isoformat(),
            "last_known_location": row.last_known_location, "owner_contact": row.owner_contact,
            "submitted_at": row.submitted_at.isoformat(),
        } for row in rows[:PAGE_SIZE]]
    return private_json({"items": items, "next_before": items[-1]["id"] if len(rows) > PAGE_SIZE else None})


def lock_report(session, report_id):
    row = session.scalar(select(CitizenReport).where(CitizenReport.id == report_id).with_for_update())
    if row is None:
        raise HTTPException(404, "Report not found.")
    return row


@router.post("/{report_id}/open-case", dependencies=[Depends(can_manage_cases)])
def open_case(report_id: ReportId, body: ApproveInput, request: Request):
    state = request.app.state
    with Session(state.engine) as session, session.begin():
        report = lock_report(session, report_id)
        if report.case_id is not None:
            return private_json({"case_id": report.case_id})
        if report.reviewed_at is not None:
            raise HTTPException(409, "This report was dismissed.")
        if body.investigation:
            lock_windows(session)
        details = {field: getattr(report, field) for field in CASE_FIELDS}
        case = insert_case(session, dict(details, reported_at=report.submitted_at, last_known_at=report.last_seen_at))
        if body.investigation:
            create_investigation(session, case.id, body.investigation, request.state.actor)
        report.case_id = case.id
        report.reviewed_at = datetime.now(timezone.utc)
        report.reviewed_by = request.state.actor
        return private_json({"case_id": case.id}, 201)


@router.post("/{report_id}/dismiss", dependencies=[Depends(can_manage_cases)])
def dismiss_report(report_id: ReportId, body: DismissInput, request: Request):
    state = request.app.state
    with Session(state.engine) as session, session.begin():
        report = lock_report(session, report_id)
        if report.case_id is not None:
            raise HTTPException(409, "A case was already opened for this report.")
        if report.reviewed_at is None:
            report.reviewed_at = datetime.now(timezone.utc)
            report.reviewed_by = request.state.actor
            report.dismissal_reason = body.reason
    return private_json({"dismissed": True})
