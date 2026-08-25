from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime

class CameraBase(BaseModel):
    camera_name: str
    location_name: str
    latitude: float
    longitude: float
    stream_url: str = "0"
    stream_type: str = "SMARTPHONE_IP" # SMARTPHONE_IP, VIDEO_FILE, RTSP, WEBCAM
    status: str = "INACTIVE"           # ACTIVE, INACTIVE, ERROR

class CameraCreate(CameraBase):
    camera_id: str

class CameraUpdate(BaseModel):
    camera_name: Optional[str] = None
    location_name: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    stream_url: Optional[str] = None
    stream_type: Optional[str] = None
    status: Optional[str] = None

class CameraResponse(CameraBase):
    camera_id: str
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True
