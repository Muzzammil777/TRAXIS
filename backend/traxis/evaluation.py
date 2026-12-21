"""Strict aggregate-only benchmark import and review for administrators."""
from hashlib import sha256
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError, model_validator
from sqlalchemy import text
from starlette.concurrency import run_in_threadpool

from .auth import can_admin
from .review import private_json

router = APIRouter(prefix="/api", dependencies=[Depends(can_admin)])
Count = Annotated[int, Field(ge=0, le=10_000_000)]
Milliseconds = Annotated[float, Field(ge=0, le=3_600_000, allow_inf_nan=False)]


class Aggregate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    format: Literal["traxis-evaluation-v1"]
    source: Literal["synthetic", "held-out-replay", "physical-cameras"]


class Appearance(Aggregate):
    kind: Literal["appearance"]
    model: Literal["mobilenet-v3-small-imagenet-v1"]
    gallery_size: Annotated[int, Field(ge=2, le=200)]
    positive_queries: Count
    negative_queries: Count
    top1: Count
    top5: Count
    top10: Count
    false_accepts: Count
    threshold: Annotated[float, Field(ge=-1, le=1, allow_inf_nan=False)]
    median_embedding_ms: Milliseconds

    @model_validator(mode="after")
    def coherent(self):
        if not self.negative_queries or not self.positive_queries:
            raise ValueError("Include both enrolled and unknown query vehicles.")
        if not self.top1 <= self.top5 <= self.top10 <= self.positive_queries or self.false_accepts > self.negative_queries:
            raise ValueError("Retrieval results exceed the query counts.")
        return self


class OCR(Aggregate):
    kind: Literal["ocr"]
    readable: Count
    exact: Count
    missed: Count
    total: Annotated[int, Field(ge=1, le=10_000_000)]
    false_candidates: Count | None

    @model_validator(mode="after")
    def coherent(self):
        if self.exact > self.readable or self.readable > self.total or self.missed + self.exact > self.total:
            raise ValueError("OCR results exceed the passage counts.")
        return self


class Feeds(Aggregate):
    kind: Literal["feeds"]
    cameras: Annotated[int, Field(ge=1, le=100)]
    seconds: Annotated[float, Field(gt=0, le=86_400, allow_inf_nan=False)]
    processed: Count
    dropped: Count
    reconnects: Count | None
    p95_processing_ms: Milliseconds | None
    maximum_reconnect_ms: Milliseconds | None


Report = Annotated[Appearance | OCR | Feeds, Field(discriminator="kind")]
report_adapter = TypeAdapter(Report)


@router.get("/evaluation-reports")
def reports(request: Request):
    with request.app.state.engine.connect() as db:
        rows = db.execute(text("""
            SELECT id,report,registered_at FROM traxis.evaluation_reports
            ORDER BY registered_at DESC,id DESC LIMIT 50
        """)).mappings()
        return private_json([{**row, "registered_at": row["registered_at"].isoformat()} for row in rows])


@router.post("/evaluation-reports")
async def add_report(request: Request):
    body = bytearray()
    async for chunk in request.stream():
        if len(chunk) + len(body) > 4096:
            raise HTTPException(413, "Choose an aggregate evaluation report of 4 KB or less.")
        body.extend(chunk)
    try:
        report = report_adapter.validate_json(body)
    except ValidationError:
        raise HTTPException(422, "The evaluation report must match the aggregate format and contain consistent counts.") from None
    return await run_in_threadpool(store_report, request, report_adapter.dump_json(report))


def store_report(request, document):
    digest = sha256(document).hexdigest()
    with request.app.state.engine.begin() as db:
        identifier = db.scalar(text("""
            INSERT INTO traxis.evaluation_reports(digest,report)
            VALUES (:digest,CAST(:report AS jsonb))
            ON CONFLICT (digest) DO UPDATE SET digest=EXCLUDED.digest RETURNING id
        """), {"digest": digest, "report": document.decode()})
    return private_json({"id": identifier})
