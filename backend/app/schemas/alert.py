from pydantic import BaseModel
from typing import Optional, Dict, Any
from datetime import datetime

class BlacklistBase(BaseModel):
    plate_number: str
    reason: str
    severity: str = "HIGH" # LOW, MEDIUM, HIGH, CRITICAL
    status: str = "ACTIVE" # ACTIVE, RESOLVED, ARCHIVED
    notes: Optional[str] = None

class BlacklistCreate(BlacklistBase):
    pass

class BlacklistUpdate(BaseModel):
    reason: Optional[str] = None
    severity: Optional[str] = None
    status: Optional[str] = None
    notes: Optional[str] = None

class BlacklistResponse(BlacklistBase):
    blacklist_id: str
    created_at: datetime

    class Config:
        from_attributes = True

class AlertBase(BaseModel):
    alert_type: str # BLACKLIST_HIT, INVALID_TRANSITION, SPEED_ANOMALY, TIME_ANOMALY
    plate_number: str
    camera_id: str
    confidence: float = 1.0
    details: Optional[str] = None
    status: str = "NEW"

class AlertCreate(AlertBase):
    detection_id: Optional[str] = None

class AlertUpdate(BaseModel):
    status: str # NEW, ACKNOWLEDGED, DISMISSED, RESOLVED

class AlertResponse(AlertBase):
    alert_id: str
    detection_id: Optional[str] = None
    timestamp: datetime
    camera_name: Optional[str] = None
    location_name: Optional[str] = None
    image_path: Optional[str] = None
    plate_crop_path: Optional[str] = None

    class Config:
        from_attributes = True
