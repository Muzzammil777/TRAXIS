import datetime
from sqlalchemy import Column, String, Float, DateTime, Enum, Integer
from backend.app.core.database import Base

class Camera(Base):
    __tablename__ = "cameras"

    camera_id = Column(String(50), primary_key=True, index=True) # e.g. "CAM_A"
    camera_name = Column(String(100), nullable=False)            # e.g. "Gandhigramam"
    location_name = Column(String(200), nullable=False)          # e.g. "Gandhigramam Junction, Karur"
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    stream_url = Column(String(500), nullable=False, default="0")
    stream_type = Column(String(50), nullable=False, default="SMARTPHONE_IP") # SMARTPHONE_IP, VIDEO_FILE, RTSP, WEBCAM
    status = Column(String(50), nullable=False, default="INACTIVE")           # ACTIVE, INACTIVE, ERROR
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)
