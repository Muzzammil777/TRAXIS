from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime

class DetectionBase(BaseModel):
    camera_id: str
    plate_number: str
    ocr_confidence: float
    vehicle_type: str = "CAR"
    image_path: Optional[str] = None
    plate_crop_path: Optional[str] = None
    direction: Optional[str] = None
    speed_kmh: Optional[float] = None

class DetectionCreate(DetectionBase):
    vehicle_id: str
    timestamp: Optional[datetime] = None

class DetectionResponse(DetectionBase):
    detection_id: str
    vehicle_id: str
    timestamp: datetime
    camera_name: Optional[str] = None
    location_name: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None

    class Config:
        from_attributes = True

class VehicleBase(BaseModel):
    plate_number: str
    vehicle_type: str = "CAR"

class VehicleResponse(VehicleBase):
    vehicle_id: str
    first_seen_at: datetime
    last_seen_at: datetime
    total_detections: int

    class Config:
        from_attributes = True

class VehicleDetailResponse(VehicleResponse):
    detections: List[DetectionResponse] = []
