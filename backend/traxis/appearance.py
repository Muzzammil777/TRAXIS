"""Authorized, bounded visual candidate search and leased laptop jobs."""

from base64 import b64encode
from datetime import timedelta
from io import BytesIO
from math import isfinite, sqrt
import logging
import os
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from PIL import Image, ImageOps
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from .auth import can_ingest, can_manage_cases
from .db import Camera, MissingCase, Sighting
from .investigations import Identifier, Window
from .observations import sighting_data
from .review import private_json


MODEL = "mobilenet-v3-small-imagenet-v1"
DIMENSIONS = 576
GALLERY_LIMIT = 200
UPLOAD_LIMIT = 5 * 1024 * 1024
router = APIRouter(prefix="/api")
MEMBER = [Depends(can_manage_cases)]
AGENT = [Depends(can_ingest)]


def enabled():
    return os.getenv("TRAXIS_PHOTO_SEARCH") == "1"


def require_enabled():
    if not enabled():
        raise HTTPException(404, "Photo search is disabled.")


def actor_key(request):
    # Staff mode supplies an immutable UUID via authorization. Names may change.
    identity = getattr(request.state, "actor_id", None)
    if identity is None:
        raise HTTPException(403, "Sign in with a named staff account for photo search.")
    return str(identity)


class Crop(BaseModel):
    left: float = Field(ge=0, lt=1)
    top: float = Field(ge=0, lt=1)
    right: float = Field(gt=0, le=1)
    bottom: float = Field(gt=0, le=1)


class SearchInput(Window):
    crop: Crop


class Completion(BaseModel):
    embedding: list[float] | None = Field(default=None, min_length=DIMENSIONS, max_length=DIMENSIONS)


def crop_reference(content, box):
    try:
        with Image.open(BytesIO(content), formats=("JPEG", "PNG", "WEBP")) as original:
            if original.width * original.height > 16_000_000:
                raise ValueError("Image dimensions exceed the limit.")
            image = ImageOps.exif_transpose(original).convert("RGB")
            crop = image.crop((round(image.width * box.left), round(image.height * box.top),
                               round(image.width * box.right), round(image.height * box.bottom)))
            if min(crop.size) < 32:
                raise ValueError("Crop is too small.")
            crop.thumbnail((384, 384))
            result = BytesIO()
            crop.save(result, "JPEG", quality=90)
            return result.getvalue()
    except (ValueError, OSError, Image.DecompressionBombError):
        raise HTTPException(422, "Choose a valid image and a vehicle crop of at least 32 by 32 pixels.") from None


def get_search(db, identifier, actor):
    row = db.execute(text("""
        SELECT * FROM traxis.appearance_searches
        WHERE id=:id AND actor=:actor AND created_at > now()-interval '24 hours'
    """), {"id": identifier, "actor": actor}).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "Photo search not found.")
    return row


@router.get("/search/image", dependencies=MEMBER)
def availability(request: Request):
    available = enabled() and getattr(request.state, "actor_id", None) is not None
    searches = []
    if available:
        with Session(request.app.state.engine) as session:
            searches = [dict(id=str(row.id), created_at=row.created_at.isoformat()) for row in session.execute(text("""
                SELECT id,created_at FROM traxis.appearance_searches WHERE actor=:actor AND state NOT IN ('cancelled','failed')
                AND created_at > now()-interval '24 hours' ORDER BY created_at DESC LIMIT 3
            """), {"actor": actor_key(request)})]
    return private_json({"enabled": available, "searches": searches})


@router.post("/search/image", dependencies=MEMBER)
async def create_search(request: Request):
    require_enabled()
    actor = actor_key(request)
    if int(request.headers.get("Content-Length") or 0) > UPLOAD_LIMIT + 16384:
        raise HTTPException(413, "Use an image of at most 5 MiB.")
    async with request.form(max_files=1, max_fields=1, max_part_size=4096) as form:
        from starlette.datastructures import UploadFile
        from pydantic import ValidationError
        file = form.get("photo")
        if not isinstance(file, UploadFile):
            raise HTTPException(422, "A reference photo is required.")
        data = await file.read(UPLOAD_LIMIT + 1)
        if len(data) > UPLOAD_LIMIT:
            raise HTTPException(413, "Use an image of at most 5 MiB.")
        try:
            window = SearchInput.model_validate_json(form.get("search", ""))
        except ValidationError:
            raise HTTPException(422, "Choose a valid search window and vehicle crop.") from None
    identifier = await run_in_threadpool(save_search, request.app.state.engine, actor, window, data)
    return private_json({"id": str(identifier)}, 202)


def save_search(engine, actor, window, data):
    if window.end - window.start > timedelta(days=7):
        raise HTTPException(422, "Photo search is limited to seven days. Narrow the date range.")
    photo = crop_reference(data, window.crop)
    identifier = uuid4()
    with Session(engine) as session, session.begin():
        session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:actor, 96302))"), {"actor": actor})
        pending = session.scalar(text("""
            SELECT count(*) FROM traxis.appearance_searches WHERE actor=:actor
            AND state IN ('pending','ready') AND created_at > now()-interval '24 hours'
        """), {"actor": actor})
        if pending >= 3:
            raise HTTPException(429, "Cancel an existing photo search before starting another.")
        if window.camera_id is not None and session.get(Camera, window.camera_id) is None:
            raise HTTPException(422, "The selected camera does not exist.")
        query = select(Sighting.id).where(Sighting.observed_at >= window.start,
                                          Sighting.observed_at < window.end)
        if window.camera_id is not None:
            query = query.where(Sighting.camera_id == window.camera_id)
        if window.location is not None:
            query = query.where(Sighting.location_name == window.location)
        ids = list(session.scalars(query.order_by(Sighting.observed_at, Sighting.id).limit(GALLERY_LIMIT + 1)))
        if len(ids) > GALLERY_LIMIT:
            raise HTTPException(422, "More than 200 sightings match this window. Narrow the time or camera filter.")
        session.execute(text("""
            INSERT INTO traxis.appearance_searches
                (id,actor,model_version,reference_jpeg,started_at,ended_at,camera_id,state)
            VALUES (:id,:actor,:model,:image,:start,:end,:camera,'pending')
        """), dict(id=identifier, actor=actor, model=MODEL, image=photo,
                   start=window.start, end=window.end, camera=window.camera_id))
        if ids:
            session.execute(text("""
                INSERT INTO traxis.appearance_gallery (search_id,sighting_id)
                SELECT :id,unnest(CAST(:ids AS bigint[]))
            """), {"id": identifier, "ids": ids})
            session.execute(text("""
                INSERT INTO traxis.appearance_embeddings (sighting_id,model_version,state)
                SELECT unnest(CAST(:ids AS bigint[])),:model,'pending'
                ON CONFLICT DO NOTHING
            """), {"ids": ids, "model": MODEL})
    return identifier


class ReviewCandidate(BaseModel):
    case_id: Identifier


@router.post("/search/image/{search_id}/candidate/{sighting_id}", dependencies=MEMBER)
def queue_candidate(search_id: UUID, sighting_id: Identifier, body: ReviewCandidate, request: Request):
    require_enabled()
    with Session(request.app.state.engine) as session, session.begin():
        actor = actor_key(request)
        search = get_search(session, search_id, actor)
        if search.state != "ready":
            raise HTTPException(409, "Wait for the reference photo to finish processing.")
        sighting = session.scalar(text("""
            SELECT gallery.sighting_id FROM traxis.appearance_gallery gallery
            JOIN traxis.appearance_embeddings feature USING(sighting_id)
            WHERE gallery.search_id=:search AND gallery.sighting_id=:sighting
            AND feature.model_version=:model AND feature.state='ready'
        """), {"search": search_id, "sighting": sighting_id, "model": search.model_version})
        if sighting is None:
            raise HTTPException(404, "Candidate not found in this search.")
        case = session.get(MissingCase, body.case_id, with_for_update=True)
        if case is None:
            raise HTTPException(404, "Case not found.")
        if case.closed_at is not None:
            raise HTTPException(409, "This case is closed.")
        params = {"case": case.id, "sighting": sighting_id}
        created = session.scalar(text("""
            INSERT INTO traxis.incidents(sighting_id,watchlist_id,watchlist_reason)
            SELECT :sighting,id,'Appearance candidate queued for manual review'
            FROM traxis.watchlist_entries WHERE case_id=:case AND retired_at IS NULL
            ON CONFLICT (sighting_id,watchlist_id) DO NOTHING RETURNING id
        """), params)
        identifier = created if created is not None else session.scalar(text("""
            SELECT incident.id FROM traxis.incidents incident
            JOIN traxis.watchlist_entries watch ON watch.id=incident.watchlist_id
            WHERE watch.case_id=:case AND watch.retired_at IS NULL AND incident.sighting_id=:sighting
        """), params)
        if identifier is None:
            raise HTTPException(409, "The case has no active watchlist entry.")
        return private_json({"incident_id": identifier, "created": created is not None})


def similarity(a, b):
    return max(-1, min(1, sum(x * y for x, y in zip(a, b, strict=True))))


@router.get("/search/image/{search_id}", dependencies=MEMBER)
def results(search_id: UUID, request: Request):
    require_enabled()
    with Session(request.app.state.engine) as session:
        row = get_search(session, search_id, actor_key(request))
        gallery = session.execute(text("""
            SELECT feature.state,feature.embedding,feature.sighting_id
            FROM traxis.appearance_gallery member
            JOIN traxis.appearance_embeddings feature
              ON feature.sighting_id=member.sighting_id AND feature.model_version=:model
            WHERE member.search_id=:id
        """), {"id": search_id, "model": row.model_version}).mappings().all()
        indexed = [item for item in gallery if item.state == "ready"]
        waiting = sum(item.state == "pending" for item in gallery)
        state = "indexing" if row.state == "ready" and waiting else row.state
        matches = []
        if state == "ready":
            scores = sorted(((similarity(row.reference_embedding, item.embedding), item.sighting_id)
                             for item in indexed), key=lambda value: (-value[0], value[1]))[:25]
            by_id = {item.id: item for item in session.scalars(
                select(Sighting).where(Sighting.id.in_([identifier for _, identifier in scores])))}
            matches = [{"similarity": score, "sighting": sighting_data(by_id[identifier])}
                       for score, identifier in scores]
    return private_json({"state": state, "items": matches, "model_version": row.model_version,
                         "total": len(gallery), "indexed": len(indexed), "waiting": waiting,
                         "skipped": len(gallery) - len(indexed) - waiting})


@router.delete("/search/image/{search_id}", dependencies=MEMBER)
def cancel(search_id: UUID, request: Request):
    require_enabled()
    with Session(request.app.state.engine) as session, session.begin():
        get_search(session, search_id, actor_key(request))
        session.execute(text("""
            UPDATE traxis.appearance_searches SET state='cancelled', reference_jpeg=NULL,
                reference_embedding=NULL,lease_id=NULL,lease_until=NULL WHERE id=:id
        """), {"id": search_id})
    return private_json({"state": "cancelled"})


def expire_jobs(db):
    db.execute(text("""
        DELETE FROM traxis.appearance_searches WHERE created_at <= now()-interval '24 hours'
    """))
    db.execute(text("""
        UPDATE traxis.appearance_searches SET state='failed',reference_jpeg=NULL,lease_id=NULL
        WHERE state='pending' AND attempts>=3 AND lease_until<=now()
    """))
    db.execute(text("""
        UPDATE traxis.appearance_embeddings SET state='skipped',lease_id=NULL
        WHERE state='pending' AND attempts>=3 AND lease_until<=now()
    """))


def purge_expired(engine):
    with Session(engine) as session, session.begin():
        expire_jobs(session)


async def maintain_appearance(engine, stopped):
    while not stopped.is_set():
        try:
            await run_in_threadpool(purge_expired, engine)
        except SQLAlchemyError:
            logging.warning("Could not purge expired appearance searches. Will retry.")
        await run_in_threadpool(stopped.wait, 60)


@router.post("/agent/appearance/claim", dependencies=AGENT)
def claim(request: Request):
    require_enabled()
    state = request.app.state
    lease = uuid4()
    with Session(state.engine) as session, session.begin():
        expire_jobs(session)
        search = session.execute(text("""
            UPDATE traxis.appearance_searches SET lease_id=:lease,lease_until=now()+interval '2 minutes',attempts=attempts+1
            WHERE id=(
                SELECT id FROM traxis.appearance_searches WHERE state='pending' AND model_version=:model
                AND (lease_until IS NULL OR lease_until<=now()) AND attempts<3
                ORDER BY created_at,id LIMIT 1 FOR UPDATE SKIP LOCKED
            )
            RETURNING reference_jpeg
        """), {"lease": lease, "model": MODEL}).first()
        if search:
            photo = memoryview(search.reference_jpeg)
            kind = "reference"
            path = None
        else:
            job = session.execute(text("""
                UPDATE traxis.appearance_embeddings AS job
                SET lease_id=:lease,lease_until=now()+interval '2 minutes',attempts=job.attempts+1
                WHERE (sighting_id,model_version)=(
                    SELECT candidate.sighting_id,candidate.model_version FROM traxis.appearance_embeddings candidate
                    WHERE candidate.state='pending' AND candidate.model_version=:model
                    AND (lease_until IS NULL OR lease_until<=now()) AND attempts<3
                    AND EXISTS (
                        SELECT 1 FROM traxis.appearance_gallery gallery
                        JOIN traxis.appearance_searches search ON search.id=gallery.search_id
                        WHERE gallery.sighting_id=candidate.sighting_id AND search.model_version=candidate.model_version
                        AND search.state IN ('pending','ready') AND search.created_at > now()-interval '24 hours'
                    )
                    ORDER BY sighting_id LIMIT 1 FOR UPDATE SKIP LOCKED
                )
                RETURNING (SELECT vehicle_path FROM traxis.sightings WHERE id=job.sighting_id)
            """), {"lease": lease, "model": MODEL}).first()
            if job is None:
                return private_json({"job": None})
            kind = "archive"
            path = job[0]
    if path is not None:
        photo = state.store.download(path)
    return private_json({"job": {"lease": str(lease), "kind": kind, "image": b64encode(photo).decode("ascii"),
                                 "model_version": MODEL}})


@router.post("/agent/appearance/{lease}/complete", dependencies=AGENT)
def complete(lease: UUID, body: Completion, request: Request):
    require_enabled()
    embedding = body.embedding
    if embedding is not None:
        if any(not isfinite(value) or abs(value) > 10 for value in embedding):
            raise HTTPException(422, "Invalid appearance embedding.")
        magnitude = sqrt(sum(value * value for value in embedding))
        if magnitude < 1e-6:
            raise HTTPException(422, "Invalid appearance embedding.")
        embedding = [value / magnitude for value in embedding]
    with Session(request.app.state.engine) as session, session.begin():
        reference = session.execute(text("""
            UPDATE traxis.appearance_searches SET state=:state, reference_embedding=CAST(:embedding AS real[]),
                reference_jpeg=NULL,lease_id=NULL,lease_until=NULL
            WHERE lease_id=:lease AND lease_until>now() AND state='pending'
        """), {"lease": lease, "state": "ready" if embedding is not None else "failed", "embedding": embedding})
        if not reference.rowcount:
            archive = session.execute(text("""
                UPDATE traxis.appearance_embeddings SET state=:state, embedding=CAST(:embedding AS real[]),
                    lease_id=NULL,lease_until=NULL
                WHERE lease_id=:lease AND lease_until>now() AND state='pending'
            """), {"lease": lease, "state": "ready" if embedding is not None else "skipped", "embedding": embedding})
            if not archive.rowcount:
                raise HTTPException(409, "This appearance lease expired or was already completed.")
    return private_json({"saved": True})
