import uuid
import datetime
from sqlalchemy import Column, String, Float, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from backend.app.core.database import Base

class Detection(Base):
    """Immutable single detection event generated after validation."""
    __tablename__ = "detections"

    detection_id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    vehicle_id = Column(String(36), ForeignKey("vehicles.vehicle_id"), nullable=False, index=True)
    camera_id = Column(String(50), ForeignKey("cameras.camera_id"), nullable=False, index=True)
    timestamp = Column(DateTime, default=datetime.datetime.utcnow, index=True)
    plate_number = Column(String(50), nullable=False, index=True)
    ocr_confidence = Column(Float, nullable=False)
    vehicle_type = Column(String(50), default="CAR")
    image_path = Column(String(500), nullable=True)
    plate_crop_path = Column(String(500), nullable=True)
    direction = Column(String(50), nullable=True) # NORTHBOUND, SOUTHBOUND, etc.
    speed_kmh = Column(Float, nullable=True)       # Estimated segment speed if available

    vehicle = relationship("Vehicle", back_populates="detections")
