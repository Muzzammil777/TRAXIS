import uuid
import datetime
from sqlalchemy import Column, String, Integer, DateTime
from sqlalchemy.orm import relationship
from backend.app.core.database import Base

class Vehicle(Base):
    """Persistent vehicle identity across multiple cameras."""
    __tablename__ = "vehicles"

    vehicle_id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    plate_number = Column(String(50), unique=True, index=True, nullable=False)
    vehicle_type = Column(String(50), default="UNKNOWN") # CAR, MOTORCYCLE, BUS, TRUCK, UNKNOWN
    first_seen_at = Column(DateTime, default=datetime.datetime.utcnow)
    last_seen_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)
    total_detections = Column(Integer, default=1)

    detections = relationship("Detection", back_populates="vehicle", cascade="all, delete-orphan")
