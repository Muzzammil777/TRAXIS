from datetime import datetime
from uuid import UUID

from sqlalchemy import BigInteger, DateTime, Float, ForeignKey, Identity, Integer, Text, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Sighting(Base):
    __tablename__ = "sightings"
    __table_args__ = {"schema": "traxis"}

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    passage_key: Mapped[str] = mapped_column(Text, unique=True)
    payload_hash: Mapped[str] = mapped_column(Text)
    camera: Mapped[str] = mapped_column(Text)
    clip_sha256: Mapped[str] = mapped_column(Text)
    passage_start_ms: Mapped[int] = mapped_column(BigInteger)
    timestamp_ms: Mapped[int] = mapped_column(BigInteger)
    frame_count: Mapped[int] = mapped_column(Integer)
    raw_ocr: Mapped[str | None] = mapped_column(Text)
    normalized_plate: Mapped[str | None] = mapped_column(Text)
    vehicle_category: Mapped[str | None] = mapped_column(Text)
    read_status: Mapped[str] = mapped_column(Text)
    vehicle_confidence: Mapped[float | None] = mapped_column(Float)
    plate_confidence: Mapped[float | None] = mapped_column(Float)
    ocr_confidence: Mapped[float | None] = mapped_column(Float)
    vehicle_path: Mapped[str] = mapped_column(Text)
    plate_path: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    camera_id: Mapped[int | None] = mapped_column(ForeignKey("traxis.cameras.id"))
    location_name: Mapped[str | None] = mapped_column(Text)
    captured_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    plate_key: Mapped[str | None] = mapped_column(Text)
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)


class Location(Base):
    __tablename__ = "locations"
    __table_args__ = {"schema": "traxis"}

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    name: Mapped[str] = mapped_column(Text, unique=True)
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)


class Camera(Base):
    __tablename__ = "cameras"
    __table_args__ = {"schema": "traxis"}

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    location_id: Mapped[int] = mapped_column(ForeignKey("traxis.locations.id"))
    source_type: Mapped[str] = mapped_column(Text)
    source_ref: Mapped[str] = mapped_column(Text)
    sample_hz: Mapped[float] = mapped_column(Float)
    mode: Mapped[str] = mapped_column(Text, server_default="stopped")
    revision: Mapped[int] = mapped_column(Integer, server_default="0")
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    recording_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CameraLink(Base):
    __tablename__ = "camera_links"
    __table_args__ = {"schema": "traxis"}

    from_camera_id: Mapped[int] = mapped_column(ForeignKey("traxis.cameras.id"), primary_key=True)
    to_camera_id: Mapped[int] = mapped_column(ForeignKey("traxis.cameras.id"), primary_key=True)


class MissingCase(Base):
    __tablename__ = "missing_cases"
    __table_args__ = {"schema": "traxis"}

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    plate: Mapped[str] = mapped_column(Text)
    vehicle_description: Mapped[str] = mapped_column(Text)
    reported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_known_location: Mapped[str] = mapped_column(Text)
    last_known_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    owner_contact: Mapped[str] = mapped_column(Text)
    contact_verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    owner_email: Mapped[str | None] = mapped_column(Text)
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    email_verified_by: Mapped[str | None] = mapped_column(Text)
    recovery_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    recovery_reason: Mapped[str | None] = mapped_column(Text)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_by: Mapped[str | None] = mapped_column(Text)


class CitizenReport(Base):
    __tablename__ = "citizen_reports"
    __table_args__ = {"schema": "traxis"}

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    receipt: Mapped[UUID] = mapped_column(Uuid, unique=True)
    plate: Mapped[str] = mapped_column(Text)
    vehicle_description: Mapped[str] = mapped_column(Text)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_known_location: Mapped[str] = mapped_column(Text)
    owner_contact: Mapped[str] = mapped_column(Text)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_by: Mapped[str | None] = mapped_column(Text)
    dismissal_reason: Mapped[str | None] = mapped_column(Text)
    case_id: Mapped[int | None] = mapped_column(ForeignKey("traxis.missing_cases.id"), unique=True)


class WatchlistEntry(Base):
    __tablename__ = "watchlist_entries"
    __table_args__ = {"schema": "traxis"}

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    case_id: Mapped[int | None] = mapped_column(ForeignKey("traxis.missing_cases.id"), unique=True)
    category: Mapped[str] = mapped_column(Text)
    plate: Mapped[str] = mapped_column(Text)
    plate_key: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text)
    active_from: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    active_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Incident(Base):
    __tablename__ = "incidents"
    __table_args__ = {"schema": "traxis"}

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    sighting_id: Mapped[int] = mapped_column(ForeignKey("traxis.sightings.id"))
    watchlist_id: Mapped[int] = mapped_column(ForeignKey("traxis.watchlist_entries.id"))
    watchlist_reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default="pending")
    reviewer: Mapped[str | None] = mapped_column(Text)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_reason: Mapped[str | None] = mapped_column(Text)


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = {"schema": "traxis"}

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("traxis.missing_cases.id"))
    sighting_id: Mapped[int] = mapped_column(ForeignKey("traxis.sightings.id"))
    channel: Mapped[str] = mapped_column(Text, server_default="email")
    requested_by: Mapped[str] = mapped_column(Text)
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class EmailAttempt(Base):
    __tablename__ = "email_attempts"
    __table_args__ = {"schema": "traxis"}

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    notification_id: Mapped[int] = mapped_column(ForeignKey("traxis.notifications.id"))
    recipient: Mapped[str] = mapped_column(Text)
    requested_by: Mapped[str] = mapped_column(Text)
    provider_key: Mapped[str] = mapped_column(Text, unique=True)
    provider_id: Mapped[str | None] = mapped_column(Text)
    payload: Mapped[dict | None] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(Text, server_default="pending")
    detail: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    next_check_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
