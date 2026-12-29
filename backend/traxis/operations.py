import re
from datetime import datetime, timezone
from time import monotonic
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from fastapi.responses import JSONResponse, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, ValidationError, model_validator
from sqlalchemy import func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased
from starlette.datastructures import UploadFile

from .auth import can_admin, can_ingest, can_manage_cases, can_view
from .camera_connections import Reference, live_reference
from .db import Camera, CameraLink, Location, MissingCase, WatchlistEntry
from .investigations import Window, create_investigation, lock_windows
from .observations import plate_key
from .camera_intelligence import FrameQuality, current_calibrations
from .notifications import notification_history
from .review import case_timeline


router = APIRouter(prefix="/api")
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
SourceType = Literal["replay", "mjpeg"]
CameraMode = Literal["stopped", "test", "running"]
FrameState = Literal["connecting", "running", "tested", "ended", "stale", "unavailable"]


class FormModel(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    @model_validator(mode="after")
    def plain_text(self):
        if any("\x00" in value for value in vars(self).values() if isinstance(value, str)):
            raise ValueError("Text contains a null character.")
        return self


class LocationInput(FormModel):
    name: Name
    latitude: float | None = Field(default=None, ge=-90, le=90, allow_inf_nan=False)
    longitude: float | None = Field(default=None, ge=-180, le=180, allow_inf_nan=False)

    @model_validator(mode="after")
    def coordinate_pair(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Enter both coordinates or leave both blank.")
        return self


class CameraDetails(FormModel):
    name: Name
    location_id: int = Field(gt=0, le=2**63 - 1)

    @model_validator(mode="after")
    def camera_name(self):
        if any(ord(character) < 32 for character in self.name):
            raise ValueError("Use a camera name without control characters.")
        return self


class CameraInput(CameraDetails):
    source_type: SourceType
    source_ref: Reference
    sample_hz: float = Field(default=1, ge=0.2, le=5, allow_inf_nan=False)
    start: bool = False
    recording_started_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def source_reference(self):
        ref = self.source_ref
        if self.source_type == "mjpeg":
            self.source_ref = live_reference(ref)
            if self.recording_started_at is not None:
                raise ValueError("Recording start time applies to replay cameras.")
        elif len(ref) > 180 or not re.fullmatch(r"[\w .()-]+\.(mp4|mov|avi|mkv|m4v)", ref, re.IGNORECASE):
            raise ValueError("Use a filename from data/clips.")
        return self


class LocationName(FormModel):
    name: Name


class CameraLinkInput(FormModel):
    from_camera_id: int = Field(gt=0, le=2**63 - 1)
    to_camera_id: int = Field(gt=0, le=2**63 - 1)

    @model_validator(mode="after")
    def distinct(self):
        if self.from_camera_id == self.to_camera_id:
            raise ValueError("Choose two different cameras.")
        return self


class CameraCommand(FormModel):
    mode: CameraMode
    sample_hz: float | None = Field(default=None, ge=0.2, le=5, allow_inf_nan=False)
    recording_started_at: AwareDatetime | None = None


class CaseVehicle(FormModel):
    plate: Annotated[str, StringConstraints(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9 -]+$")]
    vehicle_description: ShortText
    last_known_location: ShortText
    owner_contact: ShortText


class CaseInput(CaseVehicle):
    reported_at: AwareDatetime
    contact_verified: Literal[True]
    investigation: Window | None = None


class Telemetry(BaseModel):
    quality: FrameQuality | None = None
    crossings_into: int = Field(default=0, ge=0)
    crossings_out: int = Field(default=0, ge=0)
    reconnects: int = Field(default=0, ge=0)
    malformed_frames: int = Field(default=0, ge=0)
    revision: int = Field(ge=0)
    run_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    status: FrameState
    reason: Literal["invalid_source", "unreachable", "unauthorized", "no_frame", "replay_unavailable"] | None = None
    sequence: int = Field(ge=0)
    frame_at: AwareDatetime | None = None
    frame_age_ms: int | None = Field(default=None, ge=0)
    processed: int = Field(ge=0)
    dropped: int = Field(ge=0)
    elapsed_s: float = Field(ge=0, allow_inf_nan=False)
    rate_hz: float = Field(ge=0, allow_inf_nan=False)
    mean_delay_ms: float | None = Field(default=None, ge=0, allow_inf_nan=False)


def private_json(value, status_code=200):
    return JSONResponse(value, status_code=status_code, headers={"Cache-Control": "private, no-store"})


def camera_data(camera, location, *, agent=False):
    data = {"id": camera.id, "name": camera.name, "location_id": camera.location_id,
            "location": location, "source_type": camera.source_type, "sample_hz": camera.sample_hz,
            "needs_recording_time": camera.source_type == "replay" and camera.recording_started_at is None,
            "mode": camera.mode, "revision": camera.revision}
    if agent:
        data["source_ref"] = camera.source_ref
        data["recording_started_at"] = camera.recording_started_at.isoformat() if camera.recording_started_at else None
    return data


def cameras_query():
    return (select(Camera, Location.name).join(Location, Camera.location_id == Location.id)
            .where(Camera.deleted_at.is_(None)).order_by(Camera.id))


@router.get("/locations", dependencies=[Depends(can_admin)])
@router.get("/operations/locations", dependencies=[Depends(can_view)])
def locations(request: Request):
    with Session(request.app.state.engine) as session:
        return private_json([{"id": row.id, "name": row.name}
                             for row in session.scalars(select(Location).order_by(Location.name))])


@router.post("/locations", dependencies=[Depends(can_admin)])
def create_location(body: LocationInput, request: Request):
    try:
        with Session(request.app.state.engine) as session, session.begin():
            row = Location(**body.model_dump())
            session.add(row)
            session.flush()
            return private_json({"id": row.id, "name": row.name}, 201)
    except IntegrityError:
        raise HTTPException(409, "A location with this name already exists.") from None


@router.post("/locations/{location_id}/name", dependencies=[Depends(can_admin)])
def rename_location(location_id: int, body: LocationName, request: Request):
    try:
        with Session(request.app.state.engine) as session, session.begin():
            identifier = session.scalar(update(Location).where(Location.id == location_id)
                                        .values(name=body.name).returning(Location.id))
            if identifier is None:
                raise HTTPException(404, "Location not found.")
            return private_json({"id": identifier, "name": body.name})
    except IntegrityError:
        raise HTTPException(409, "A location with this name already exists.") from None


@router.get("/camera-links", dependencies=[Depends(can_admin)])
def list_camera_links(request: Request):
    source, target = aliased(Camera), aliased(Camera)
    query = select(CameraLink, source.name, target.name).join(
        source, source.id == CameraLink.from_camera_id).join(target, target.id == CameraLink.to_camera_id
        ).order_by(CameraLink.from_camera_id, CameraLink.to_camera_id)
    with Session(request.app.state.engine) as session:
        return private_json([{"from_camera_id": link.from_camera_id, "to_camera_id": link.to_camera_id,
                              "from_camera": start, "to_camera": end} for link, start, end in session.execute(query)])


@router.post("/camera-links", dependencies=[Depends(can_admin)])
def create_camera_link(body: CameraLinkInput, request: Request):
    with Session(request.app.state.engine) as session, session.begin():
        nodes = (body.from_camera_id, body.to_camera_id)
        active = list(session.scalars(select(Camera.id).where(Camera.id.in_(nodes), Camera.deleted_at.is_(None))
                                      .order_by(Camera.id).with_for_update()))
        if len(active) != 2:
            raise HTTPException(404, "Choose two registered cameras.")
        session.execute(insert(CameraLink).values(**body.model_dump()).on_conflict_do_nothing())
        return private_json(body.model_dump(), 201)


@router.delete("/camera-links/{start}/{end}", dependencies=[Depends(can_admin)], status_code=204)
def delete_camera_link(start: int, end: int, request: Request):
    with Session(request.app.state.engine) as session, session.begin():
        link = session.get(CameraLink, (start, end))
        if link is not None:
            session.delete(link)
    return Response(status_code=204)


@router.post("/cameras", dependencies=[Depends(can_admin)])
def create_camera(body: CameraInput, request: Request):
    with Session(request.app.state.engine) as session, session.begin():
        location = session.get(Location, body.location_id)
        if location is None:
            raise HTTPException(404, "Location not found.")
        camera = Camera(**body.model_dump(exclude={"start"}),
                        mode="running" if body.start and body.source_type == "mjpeg" else "stopped")
        session.add(camera)
        session.flush()
        return private_json(camera_data(camera, location.name), 201)


@router.get("/cameras", dependencies=[Depends(can_admin)])
def camera_settings(request: Request):
    with Session(request.app.state.engine) as session:
        return private_json([camera_data(camera, location, agent=True)
                             for camera, location in session.execute(cameras_query())])


@router.post("/cameras/{camera_id}/details", dependencies=[Depends(can_admin)])
def update_camera_details(camera_id: Annotated[int, Path(gt=0, le=2**63 - 1)],
                          body: CameraDetails, request: Request):
    with Session(request.app.state.engine) as session, session.begin():
        location = session.get(Location, body.location_id)
        if location is None:
            raise HTTPException(404, "Location not found.")
        camera = session.get(Camera, camera_id, with_for_update=True)
        if camera is None or camera.deleted_at is not None:
            raise HTTPException(404, "Camera not found.")
        relocated = camera.location_id != location.id
        camera.name, camera.location_id = body.name, location.id
        calibration = current_calibrations(session, [camera_id]).get(camera_id) if relocated else None
        calibration_changed = bool(calibration and any(calibration["configuration"].values()))
        if calibration_changed or (relocated and camera.source_type == "phone"):
            camera.revision += 1
        if calibration_changed:
            session.execute(text("""
                INSERT INTO traxis.camera_calibrations (camera_id,revision,actor,configuration)
                VALUES (:camera,:revision,:actor,jsonb_build_object('coverage_verified',false))
            """), {"camera": camera_id, "revision": camera.revision, "actor": request.state.actor})
        saved = camera_data(camera, location.name)
    if calibration_changed and saved["source_type"] != "phone":
        update_preview_revision(request.app.state, camera_id, saved["revision"], saved["mode"])
    return private_json(saved)


@router.post("/cameras/{camera_id}/mode", dependencies=[Depends(can_admin)])
def set_mode(camera_id: int, body: CameraCommand, request: Request):
    with Session(request.app.state.engine) as session, session.begin():
        values = body.model_dump(exclude_unset=True)
        if values.get("sample_hz") is None:
            values.pop("sample_hz", None)
        query = update(Camera).where(Camera.id == camera_id, Camera.deleted_at.is_(None))
        if "recording_started_at" in values:
            query = query.where(Camera.source_type == "replay")
        if body.mode == "test":
            query = query.where(Camera.source_type != "phone")
        updated = session.execute(query.values(
            **values, revision=Camera.revision + 1).returning(Camera.revision, Camera.source_type)).first()
        if updated is None:
            raise HTTPException(404, "Camera not found.")
        revision, source_type = updated
    if source_type != "phone":
        update_preview_revision(request.app.state, camera_id, revision, body.mode)
    return private_json({"revision": revision, "mode": body.mode})


@router.delete("/cameras/{camera_id}", dependencies=[Depends(can_admin)], status_code=204)
def delete_camera(camera_id: int, request: Request):
    state = request.app.state
    with Session(state.engine) as session, session.begin():
        revision = session.scalar(update(Camera).where(Camera.id == camera_id, Camera.deleted_at.is_(None))
                                  .values(deleted_at=func.now(), mode="stopped", revision=Camera.revision + 1)
                                  .returning(Camera.revision))
        if revision is None:
            revision = session.scalar(select(Camera.revision).where(Camera.id == camera_id))
        if revision is None:
            raise HTTPException(404, "Camera not found.")
    update_preview_revision(state, camera_id, revision, "stopped")
    return Response(status_code=204)


def update_preview_revision(state, camera_id, revision, mode):
    with state.preview_lock:
        current = state.camera_revisions.get(camera_id)
        if current is None or current[0] < revision:
            state.camera_revisions[camera_id] = (revision, mode)
            state.previews.pop(camera_id, None)


@router.get("/agent/cameras", dependencies=[Depends(can_ingest)])
def agent_cameras(request: Request):
    state = request.app.state
    with Session(state.engine) as session:
        laptop = cameras_query().where(Camera.source_type.in_(("mjpeg", "replay")))
        rows = [camera_data(camera, location, agent=True) for camera, location in session.execute(laptop)]
        profiles = current_calibrations(session, [row["id"] for row in rows])
        for row in rows:
            if row["id"] in profiles:
                row["calibration"] = profiles[row["id"]]["configuration"]

    with state.preview_lock:
        for row in rows:
            current = state.camera_revisions.get(row["id"])
            if current is None or current[0] <= row["revision"]:
                state.camera_revisions[row["id"]] = (row["revision"], row["mode"])
    return private_json(rows)


class Heartbeat(BaseModel):
    queued_uploads: int = Field(ge=0)
    rejected_uploads: int = Field(ge=0)
    low_disk: bool
    queue_error: bool
    last_upload_at: AwareDatetime | None


@router.post("/agent/heartbeat", dependencies=[Depends(can_ingest)], status_code=204)
def heartbeat(request: Request, body: Heartbeat):
    state = request.app.state
    with state.preview_lock:
        state.worker_check_in = (monotonic(), datetime.now(timezone.utc).isoformat(), body.model_dump(mode="json"))


def worker_data(state):
    check_in = state.worker_check_in
    if check_in is None:
        return {"status": "unsupported" if state.previews else "waiting", "last_seen_at": None}
    received, seen, data = check_in
    return {**data, "status": "connected" if monotonic() - received <= 15 else "offline",
            "last_seen_at": seen}


@router.get("/worker-status", dependencies=[Depends(can_admin)])
def worker_status(request: Request):
    with request.app.state.preview_lock:
        return private_json(worker_data(request.app.state))


def current_preview(state, camera_id, revision):
    current = state.previews.get(camera_id)
    return current if current and current[0].revision == revision else None


@router.post("/agent/cameras/{camera_id}/preview", dependencies=[Depends(can_ingest)])
async def publish_preview(camera_id: int, request: Request):
    state = request.app.state
    length = request.headers.get("content-length", "")
    if not length.isdecimal() or int(length) > 560_000:
        raise HTTPException(413, "Preview request is too large.")
    async with request.form(max_files=1, max_fields=1, max_part_size=2048) as parts:
        try:
            stats = Telemetry.model_validate_json(parts.get("telemetry", ""))
        except ValidationError:
            raise HTTPException(422, "Invalid camera telemetry.") from None
        upload = parts.get("image")
        image = await upload.read(550_001) if isinstance(upload, UploadFile) else None
    if image and (len(image) > 550_000 or not image.startswith(b"\xff\xd8") or not image.endswith(b"\xff\xd9")):
        raise HTTPException(422, "Invalid JPEG preview.")
    with state.preview_lock:
        config = state.camera_revisions.get(camera_id)
        if config is None or stats.revision != config[0] or config[1] == "stopped":
            raise HTTPException(409, "Camera settings changed.")
        previous = current_preview(state, camera_id, stats.revision)
        if not image and previous and previous[0].run_id == stats.run_id:
            image = previous[1]
        state.previews[camera_id] = (stats, image, monotonic())
    return Response(status_code=204)


@router.get("/operations", dependencies=[Depends(can_view)])
def operations(request: Request):
    return private_json(camera_health(request.app.state))


def camera_health(state):
    with Session(state.engine) as session:
        rows = [camera_data(camera, location) for camera, location in session.execute(cameras_query())]
    now = monotonic()
    with state.preview_lock:
        for row in rows:
            row["worker_status"] = "unsupported" if row["source_type"] == "phone" else worker_data(state)["status"]
            preview = current_preview(state, row["id"], row["revision"])
            row["status"] = "stopped" if row["mode"] == "stopped" else "waiting"
            if not preview or row["mode"] == "stopped":
                continue
            stats, image, received = preview
            row.update(stats.model_dump(mode="json", exclude={"revision"}))
            row["has_image"] = bool(image)
            if stats.frame_age_ms is not None:
                row["frame_age_ms"] += max(0, int((now - received) * 1000))
            if now - received > 5 and stats.status not in {"ended", "tested"}:
                row["status"] = "stale" if row["source_type"] == "mjpeg" and image else "waiting"
                row["reason"] = "preview_timeout"
            elif row["source_type"] == "mjpeg" and stats.status == "running" and (
                row["frame_age_ms"] is not None and row["frame_age_ms"] > 3000
            ):
                row["status"] = "stale"
    return rows


@router.get("/cameras/{camera_id}/preview", dependencies=[Depends(can_view)])
def preview_frame(camera_id: int, request: Request):
    state = request.app.state
    with state.preview_lock:
        current = state.previews.get(camera_id)
        image = current[1] if current else None
    if not image:
        raise HTTPException(404, "Camera frame unavailable.")
    return Response(image, media_type="image/jpeg",
                    headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


def case_data(row):
    return {"id": row.id, "plate": row.plate, "vehicle_description": row.vehicle_description,
            "reported_at": row.reported_at.isoformat(), "last_known_location": row.last_known_location,
            "last_known_at": row.last_known_at.isoformat() if row.last_known_at else None,
            "owner_contact": row.owner_contact, "contact_verified_at": row.contact_verified_at.isoformat(),
            "owner_email": row.owner_email, "email_verified_at": row.email_verified_at.isoformat() if row.email_verified_at else None,
            "email_verified_by": row.email_verified_by, "closed_at": row.closed_at.isoformat() if row.closed_at else None,
            "closed_by": row.closed_by, "recovery_reason": row.recovery_reason,
            "recovery_verified_at": row.recovery_verified_at.isoformat() if row.recovery_verified_at else None}


@router.get("/cases", dependencies=[Depends(can_manage_cases)])
def list_cases(request: Request, status: Literal["all", "open", "closed"] = "all",
               plate: Annotated[str | None, Query(max_length=32)] = None,
               before: Annotated[int | None, Query(gt=0, le=2**63 - 1)] = None):
    page_size = 50
    query = select(MissingCase.id, MissingCase.plate, MissingCase.reported_at,
                   MissingCase.last_known_location, MissingCase.closed_at).order_by(MissingCase.id.desc()).limit(page_size + 1)
    if status != "all":
        query = query.where(MissingCase.closed_at.is_(None) if status == "open" else MissingCase.closed_at.is_not(None))
    if plate:
        key = plate_key(plate)
        if not key:
            raise HTTPException(422, "Check the registration plate.")
        query = query.where(func.upper(func.translate(MissingCase.plate, " -", "")) == key)
    if before is not None:
        query = query.where(MissingCase.id < before)
    with Session(request.app.state.engine) as session:
        rows = session.execute(query).all()
    items = [{"id": row.id, "plate": row.plate, "reported_at": row.reported_at.isoformat(),
              "last_known_location": row.last_known_location,
              "closed_at": row.closed_at.isoformat() if row.closed_at else None} for row in rows[:page_size]]
    return private_json({"items": items, "next_before": items[-1]["id"] if len(rows) > page_size else None})


@router.post("/cases", dependencies=[Depends(can_manage_cases)])
def create_case(body: CaseInput, request: Request):
    with Session(request.app.state.engine) as session, session.begin():
        if body.investigation:
            lock_windows(session)
        row = insert_case(session, body.model_dump(exclude={"contact_verified", "investigation"}))
        if body.investigation:
            create_investigation(session, row.id, body.investigation, request.state.actor)
        return private_json(dict(case_data(row), timeline=[], last_verified_sighting=None, notifications=[],
                                 email_provider_configured=request.app.state.email_provider_configured), 201)


def insert_case(session, details):
    key = plate_key(details["plate"])
    if key is None:
        raise HTTPException(422, "Enter a plate using letters, numbers, spaces or hyphens.")
    row = MissingCase(**details)
    session.add(row)
    session.flush()
    session.add(WatchlistEntry(case_id=row.id, category="missing", plate=row.plate, plate_key=key,
                               reason="Vehicle reported missing", active_from=row.reported_at))
    return row


@router.get("/cases/{case_id}", dependencies=[Depends(can_manage_cases)])
def get_case(case_id: int, request: Request):
    with Session(request.app.state.engine) as session:
        row = session.get(MissingCase, case_id)
        if row is None:
            raise HTTPException(404, "Case not found.")
        return private_json(dict(case_data(row), **case_timeline(session, case_id),
                                 notifications=notification_history(session, case_id),
                                 email_provider_configured=request.app.state.email_provider_configured))
