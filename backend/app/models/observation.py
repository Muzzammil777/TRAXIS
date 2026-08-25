import uuid
import datetime
from sqlalchemy import Column, String, Float, DateTime, Integer, Boolean, ForeignKey
from backend.app.core.database import Base

class Observation(Base):
    """Raw AI inference observation layer before temporal validation."""
    __tablename__ = "observations"

    observation_id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    camera_id = Column(String(50), ForeignKey("cameras.camera_id"), nullable=False, index=True)
    local_track_id = Column(Integer, nullable=False, index=True)
    frame_index = Column(Integer, nullable=False)
    timestamp = Column(DateTime, default=datetime.datetime.utcnow, index=True)
    raw_plate = Column(String(50), nullable=False)
    normalized_plate = Column(String(50), nullable=False, index=True)
    ocr_confidence = Column(Float, nullable=False)
    plate_confidence = Column(Float, nullable=False)
    image_path = Column(String(500), nullable=True)
    plate_crop_path = Column(String(500), nullable=True)
    validation_status = Column(String(50), default="PENDING") # VALID, REJECTED, PENDING
    is_validated = Column(Boolean, default=False)
