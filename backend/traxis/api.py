import asyncio
import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from hashlib import sha256
from io import BytesIO
from threading import Event, Lock
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from PIL import Image
from pydantic import AwareDatetime, BaseModel, Field, ValidationError, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from .config import ConfigError, db_engine, check_connection, setting
from .edge import Phone, authorize_phone, check_phone
from .auth import can_view, can_ingest, complete_audit
from .appearance import enabled as appearance_enabled, maintain_appearance, router as appearance_router
from .staff import router as staff_router
from .governance import router as governance_router
from .camera_intelligence import router as camera_intelligence_router, sample_camera_history
from .camera_connections import router as camera_connections_router
from .case_actions import router as case_actions_router
from .casework import router as casework_router
from .evaluation import router as evaluation_router
from .citizen_reports import ReportRate, router as citizen_reports_router
from .citizen_portal import configured_secret as citizen_secret, router as citizen_portal_router
from .db import Camera, Location, Sighting
from .operations import router
from .investigations import lock_windows, populate_matches, router as investigations_router
from .observations import plate_key
from .email_worker import configured_provider, run_email_worker
from .review import match_sighting, router as review_router, with_review_statuses
from .readiness import Readiness
from .storage import EvidenceStore
from .traffic import router as traffic_router
from .traffic_insights import router as traffic_insights_router
from .traffic_forecast import router as traffic_forecast_router
from .parking import router as parking_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        mode = os.getenv("TRAXIS_AUTH_MODE", "legacy")
        if mode not in {"legacy", "hybrid", "staff"}:
            raise ConfigError("TRAXIS_AUTH_MODE")
        app.state.auth_mode = mode
        app.state.login_rate = ReportRate()
        if mode != "legacy":
            app.state.publishable_key = setting("TRAXIS_SUPABASE_PUBLISHABLE_KEY")
            app.state.auth_url = setting("SUPABASE_URL").rstrip("/")
        days = os.getenv("TRAXIS_RETENTION_DAYS", "").strip()
        if days and (not days.isdecimal() or len(days) > 5 or not 1 <= int(days) <= 36500):
            raise ConfigError("TRAXIS_RETENTION_DAYS")
        app.state.retention_days = int(days) if days else None
        tokens = {"ingest": setting("TRAXIS_INGEST_TOKEN")}
        if mode != "staff":
            tokens["view"] = setting("TRAXIS_VIEW_TOKEN")
        for role in (() if mode == "staff" else ("admin", "case", "review")):
            try:
                tokens[role] = setting(f"TRAXIS_{role.upper()}_TOKEN")
            except ConfigError:
                pass
        if len(set(tokens.values())) != len(tokens):
            raise ConfigError("TRAXIS access tokens must be distinct.")
        app.state.tokens = tokens
        app.state.edge_enabled = os.getenv("TRAXIS_EDGE_ENABLED") == "1"
        app.state.reviewer = setting("TRAXIS_REVIEWER_NAME") if "review" in tokens else None
        try:
            app.state.case_staff = setting("TRAXIS_CASE_STAFF_NAME")
        except ConfigError:
            app.state.case_staff = "Case staff"
        url = setting("SUPABASE_URL")
        bucket = setting("SUPABASE_STORAGE_BUCKET")
        secret = setting("SUPABASE_SECRET_KEY")
        if not url.startswith("https://"):
            raise ConfigError("SUPABASE_URL")
        engine = db_engine()
    except ConfigError as error:
        raise RuntimeError(str(error)) from None
    store = EvidenceStore(url, bucket, secret)
    provider = None
    worker = None
    appearance_cleanup = None
    camera_history = None
    stop_worker = Event()
    try:
        try:
            await run_in_threadpool(check_connection, engine)
        except Exception:
            raise RuntimeError("PostgreSQL connection failed. Check DATABASE_URL and network access.") from None
        try:
            await run_in_threadpool(store.check_private_bucket)
        except (HTTPException, ValueError):
            raise RuntimeError("Verify SUPABASE_URL, SUPABASE_SECRET_KEY and the private SUPABASE_STORAGE_BUCKET.") from None
        app.state.engine = engine
        app.state.store = store
        app.state.readiness = Readiness(engine, store)
        app.state.preview_lock = Lock()
        app.state.worker_check_in = None
        app.state.previews = {}
        app.state.camera_revisions = {}
        app.state.camera_tests = {}
        app.state.report_rate = ReportRate()
        app.state.citizen_code_secret = citizen_secret()
        app.state.citizen_code_rate = ReportRate()
        app.state.citizen_verify_rate = ReportRate()
        provider = configured_provider()
        app.state.email_provider_configured = provider is not None
        app.state.citizen_mail_provider = provider
        if provider:
            worker = asyncio.create_task(run_email_worker(engine, provider, stop_worker))
        if appearance_enabled():
            appearance_cleanup = asyncio.create_task(maintain_appearance(engine, stop_worker))
        if os.getenv("TRAXIS_CAMERA_INTELLIGENCE") == "1":
            camera_history = asyncio.create_task(sample_camera_history(app.state, stop_worker))
        yield
    finally:
        stop_worker.set()
        if worker:
            await worker
        if appearance_cleanup:
            await appearance_cleanup
        if camera_history:
            await camera_history
        if provider:
            provider.client.close()
        store.client.close()
        engine.dispose()


app = FastAPI(title="TRAXIS", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
origins = ["http://localhost:5173", "http://127.0.0.1:5173"]
try:
    origins.append(setting("TRAXIS_FRONTEND_ORIGIN"))
except ConfigError:
    pass
app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["GET", "POST", "DELETE"],
                   allow_headers=["Authorization", "Content-Type"])

app.middleware("http")(complete_audit)
app.include_router(staff_router)
app.include_router(governance_router)
app.include_router(router)
app.include_router(investigations_router)
app.include_router(appearance_router)
app.include_router(camera_connections_router)
app.include_router(camera_intelligence_router)
app.include_router(review_router)
app.include_router(case_actions_router)
app.include_router(casework_router)
app.include_router(evaluation_router)
app.include_router(traffic_router)
app.include_router(traffic_insights_router)
app.include_router(traffic_forecast_router)
app.include_router(parking_router)
app.include_router(citizen_reports_router)
app.include_router(citizen_portal_router)


@app.exception_handler(SQLAlchemyError)
async def database_error(request: Request, error: SQLAlchemyError):
    return JSONResponse({"detail": "Sighting database is unavailable."}, status_code=503)


Confidence = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Milliseconds = Annotated[int, Field(ge=0, le=2**63 - 1)]
MAX_IMAGE = 5 * 1024 * 1024


class Passage(BaseModel):
    vehicle_category: Literal['car', 'motorcycle', 'bus', 'truck'] | None = None
    camera: str = Field(min_length=1, max_length=120)
    clip_sha256: Digest
    first_frame: Milliseconds
    track_id: int = Field(ge=1, le=2**31 - 1)
    passage_start_ms: Milliseconds
    timestamp_ms: Milliseconds
    frame_count: int = Field(ge=1, le=2**31 - 1)
    raw_ocr: str | None = Field(default=None, max_length=512)
    read_status: Literal["readable", "uncertain", "unreadable"]
    vehicle_confidence: Confidence | None = None
    plate_confidence: Confidence | None = None
    ocr_confidence: Confidence | None = None
    camera_id: Annotated[int, Field(gt=0, le=2**63 - 1)] | None = None
    captured_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def validate_passage(self):
        self.camera = self.camera.strip()
        if not self.camera or any(ord(c) < 32 for c in self.camera) or "\x00" in (self.raw_ocr or ""):
            raise ValueError("Invalid camera label or OCR text.")
        if self.timestamp_ms < self.passage_start_ms:
            raise ValueError("Evidence timestamp precedes passage.")
        if self.read_status != "unreadable" and not (self.raw_ocr or "").strip():
            raise ValueError("Plate text is required for a reading.")
        if self.camera_id is None and self.captured_at is not None:
            raise ValueError("Live capture time requires a registered camera.")
        return self


class PhonePassage(Passage, extra="forbid", strict=True):
    camera_id: int = Field(gt=0, le=2**63 - 1)
    captured_at: AwareDatetime

    @field_validator("captured_at", mode="before")
    @classmethod
    def require_capture_string(cls, value):
        if not isinstance(value, str) or "T" not in value:
            raise ValueError("Use a timestamp with a UTC offset.")
        return datetime.fromisoformat(value)


async def read_image(upload, *, required=False):
    if upload is None and not required:
        return None
    if not isinstance(upload, UploadFile):
        raise HTTPException(422, "A JPEG evidence image is required.")
    content = await upload.read(MAX_IMAGE + 1)
    if len(content) > MAX_IMAGE:
        raise HTTPException(413, "Evidence images must be at most 5 MiB each.")
    try:
        with Image.open(BytesIO(content), formats=["JPEG"]) as image:
            if image.width * image.height > 16_000_000:
                raise ValueError("Image dimensions exceed the limit.")
            image.load()
    except (OSError, ValueError, Image.DecompressionBombError):
        raise HTTPException(422, "Evidence must be a valid JPEG.") from None
    return content


def save_passage(state, passage, vehicle, plate, phone: Phone | None = None):
    data = passage.model_dump(exclude={"first_frame", "track_id"})
    key_plate = plate_key(passage.raw_ocr) if passage.read_status != "unreadable" else None
    data.update(plate_key=key_plate, normalized_plate=key_plate, observed_at=passage.captured_at)
    if key_plate is None:
        data["read_status"] = "unreadable"
    legacy = passage.camera_id is None
    identity = (passage.camera if legacy else f"camera-id:{passage.camera_id}", passage.clip_sha256,
                str(passage.first_frame), str(passage.track_id))
    # A free-form legacy camera name can equal "camera-id:123". Separate
    # device keys from that namespace without changing any laptop keys.
    if phone is not None:
        if passage.camera_id != phone.camera_id or passage.captured_at is None:
            raise HTTPException(403, "Camera access denied.")
        identity = ("edge-v1", *identity)
    key = sha256("\n".join(identity).encode()).hexdigest()
    exclude = {"camera_id", "captured_at"} if legacy else {"camera"}
    if passage.vehicle_category is None:
        exclude.add("vehicle_category")
    payload_hash = sha256(passage.model_dump_json(exclude=exclude).encode() + sha256(vehicle).digest()
                          + (sha256(plate).digest() if plate is not None else b"")).hexdigest()
    lookup = select(Sighting.id, Sighting.payload_hash, Sighting.captured_at).where(Sighting.passage_key == key)

    def reply(row):
        # Replaying an interrupted recording can pick a different best frame for the same passage.
        registered_replay = not legacy and passage.captured_at is None and row.captured_at is None
        if row.payload_hash != payload_hash and not registered_replay:
            raise HTTPException(409, "This passage already has a different saved result.")
        return {"id": row.id, "created": False}

    with Session(state.engine) as session:
        if phone is not None:
            check_phone(session, phone)
        if not legacy:
            source = session.execute(select(Camera, Location).join(Location, Camera.location_id == Location.id)
                                     .where(Camera.id == passage.camera_id)).one_or_none()
            expected = "phone" if phone else ("mjpeg" if passage.captured_at is not None else "replay")
            if source is None or source[0].source_type != expected:
                raise HTTPException(422, "Passage source does not match the registered camera.")
        existing = session.execute(lookup).one_or_none()
        if existing is None and not legacy:
            camera, location = source
            data.update(camera=camera.name, location_name=location.name, latitude=location.latitude,
                        longitude=location.longitude)
            if passage.captured_at is None and camera.recording_started_at is not None:
                try:
                    data["observed_at"] = camera.recording_started_at + timedelta(milliseconds=passage.timestamp_ms)
                except OverflowError:
                    raise HTTPException(422, "Recording offset exceeds the supported date range.") from None
    if existing is not None:
        return reply(existing)

    mode = "live" if passage.captured_at is not None else "replay"
    prefix = f"{mode}/{key}/{payload_hash}"
    # Concurrent retries must never delete the winning request's files.
    if phone is not None:
        prefix += f"/{uuid4().hex}"
    vehicle_path = f"{prefix}/vehicle.jpg"
    plate_path = f"{prefix}/plate.jpg" if plate is not None else None
    discard = phone is not None
    try:
        state.store.upload(vehicle_path, vehicle)
        if plate_path is not None:
            state.store.upload(plate_path, plate)

        statement = insert(Sighting).values(
            **data, passage_key=key, payload_hash=payload_hash, vehicle_path=vehicle_path, plate_path=plate_path,
        ).on_conflict_do_nothing(index_elements=[Sighting.passage_key]).returning(Sighting.id)
        with Session(state.engine) as session, session.begin():
            lock_windows(session, ingest=True)
            if phone is not None:
                check_phone(session, phone)
            new_id = session.scalar(statement)
            if new_id is None:
                return reply(session.execute(lookup).one())
            match_sighting(session, new_id, key_plate, data["observed_at"])
            if key_plate and data["observed_at"]:
                populate_matches(session, sighting_id=new_id)
            # An indeterminate COMMIT may have succeeded. Preserve its evidence.
            discard = False
    finally:
        if discard:
            try:
                state.store.discard_attempt([p for p in (vehicle_path, plate_path) if p])
            except HTTPException:
                logging.warning("Uncommitted phone evidence needs reconciliation.")
    return {"id": new_id, "created": True}


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/ready")
def ready(request: Request):
    result = request.app.state.readiness.probe()
    return JSONResponse(result, status_code=200 if result["status"] == "ready" else 503,
                        headers={"Cache-Control": "no-store"})


@app.post("/api/sightings", dependencies=[Depends(can_ingest)])
async def ingest(request: Request):
    return await receive_passage(request)


@app.get("/api/edge/cameras/{camera_id}")
def phone_config(config: dict = Depends(authorize_phone)):
    return JSONResponse(config, headers={"Cache-Control": "private, no-store"})


@app.post("/api/edge/cameras/{camera_id}/sightings")
async def phone_ingest(request: Request, phone: Phone = Depends(authorize_phone)):
    return await receive_passage(request, phone)


async def receive_passage(request: Request, phone: Phone | None = None):
    readiness = await run_in_threadpool(request.app.state.readiness.probe)
    if readiness["status"] != "ready":
        raise HTTPException(503, "Sighting intake is unavailable until the release readiness checks pass.")
    length = request.headers.get("content-length", "")
    if phone and (len(request.headers.getlist("content-length")) != 1 or not length.isdecimal()
                  or "transfer-encoding" in request.headers):
        raise HTTPException(411, "A fixed request length is required.")
    if length.isdecimal() and (len(length) > 10 or int(length) > MAX_IMAGE * 2 + 65536):
        raise HTTPException(413, "Evidence request is too large.")
    async with request.form(max_files=2, max_fields=1, max_part_size=4096) as parts:
        try:
            metadata = parts.get("metadata", "")
            if not isinstance(metadata, str):
                raise HTTPException(422, "Invalid passage metadata.")
            passage = (PhonePassage if phone else Passage).model_validate_json(metadata)
        except ValidationError:
            raise HTTPException(422, "Invalid passage metadata.") from None
        if phone:
            if passage.camera_id != phone.camera_id:
                raise HTTPException(403, "Camera access denied.")
            if (len(parts.multi_items()) != len(parts)
                    or set(parts) - {"metadata", "plate", "vehicle"}):
                raise HTTPException(422, "Unexpected evidence fields.")
        vehicle = await read_image(parts.get("vehicle"), required=True)
        plate = await read_image(parts.get("plate"))
    if plate is None and any(value is not None for value in
                             (passage.raw_ocr, passage.plate_confidence, passage.ocr_confidence)):
        raise HTTPException(422, "A plate crop is required with plate model output.")
    result = await run_in_threadpool(save_passage, request.app.state, passage, vehicle, plate, phone)
    return JSONResponse(result, status_code=201 if result["created"] else 200)


@app.get("/api/sightings", dependencies=[Depends(can_view)])
def sightings(request: Request, limit: Annotated[int, Query(ge=1, le=100)] = 100,
              before: Annotated[int | None, Query(ge=1, le=2**63 - 1)] = None,
              camera_id: Annotated[int | None, Query(ge=1, le=2**63 - 1)] = None,
              plate: Annotated[str | None, Query(max_length=64)] = None,
              camera: Annotated[str | None, Query(max_length=120)] = None,
              source: Literal["all", "live", "replay"] = "all",
              start: AwareDatetime | None = None, end: AwareDatetime | None = None):
    if start is not None and end is not None and start >= end:
        raise HTTPException(422, "The end time must be after the start time.")
    query = select(Sighting).order_by(Sighting.id.desc()).limit(limit)
    if before is not None:
        query = query.where(Sighting.id < before)
    if camera_id is not None:
        query = query.where(Sighting.camera_id == camera_id)
    if camera is not None:
        query = query.where(func.lower(Sighting.camera) == camera.strip().lower())
    if source == "live":
        query = query.where(Sighting.captured_at.is_not(None))
    elif source == "replay":
        query = query.where(Sighting.captured_at.is_(None))
    observed = func.coalesce(Sighting.observed_at, Sighting.captured_at)
    if start is not None:
        query = query.where(observed >= start)
    if end is not None:
        query = query.where(observed < end)
    if plate is not None:
        key = plate_key(plate)
        if key is None:
            raise HTTPException(422, "Enter a plate using letters, numbers, spaces or hyphens.")
        query = query.where(Sighting.plate_key == key)
    with Session(request.app.state.engine) as session:
        items = with_review_statuses(session, list(session.scalars(query)))
    return JSONResponse(items, headers={"Cache-Control": "private, no-store"})


@app.get("/api/sightings/{sighting_id}", dependencies=[Depends(can_view)])
def sighting(request: Request, sighting_id: int):
    with Session(request.app.state.engine) as session:
        row = session.get(Sighting, sighting_id)
        if row is None:
            raise HTTPException(404, "Sighting not found.")
        return JSONResponse(with_review_statuses(session, [row])[0], headers={"Cache-Control": "private, no-store"})


@app.get("/api/sightings/{sighting_id}/evidence/{kind}", dependencies=[Depends(can_view)])
def evidence(request: Request, sighting_id: int, kind: Literal["vehicle", "plate"]):
    with Session(request.app.state.engine) as session:
        row = session.get(Sighting, sighting_id)
        path = (row.vehicle_path if kind == "vehicle" else row.plate_path) if row else None
    if not path:
        raise HTTPException(404, "Evidence image not found.")
    image = request.app.state.store.download(path)
    return Response(image, media_type="image/jpeg",
                    headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})
