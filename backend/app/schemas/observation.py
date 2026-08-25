from pydantic import BaseModel
from typing import Optional
from datetime import datetime

class ObservationBase(BaseModel):
    camera_id: str
    local_track_id: int
    frame_index: int
    raw_plate: str
    normalized_plate: str
    ocr_confidence: float
    plate_confidence: float
    image_path: Optional[str] = None
    plate_crop_path: Optional[str] = None
    validation_status: str = "PENDING"
    is_validated: bool = False

class ObservationCreate(ObservationBase):
    pass

class ObservationResponse(ObservationBase):
    observation_id: str
    timestamp: datetime

    class Config:
        from_attributes = True
