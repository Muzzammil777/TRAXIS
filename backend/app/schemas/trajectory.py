from pydantic import BaseModel
from typing import List, Optional, Dict, Any
from datetime import datetime

class TrajectoryNode(BaseModel):
    camera_id: str
    camera_name: str
    location_name: str
    latitude: float
    longitude: float
    timestamp: datetime
    detection_id: Optional[str] = None
    observation_type: str = "OBSERVED" # OBSERVED vs INFERRED
    ocr_confidence: Optional[float] = None
    plate_crop_path: Optional[str] = None

class TrajectoryEdge(BaseModel):
    from_camera: str
    to_camera: str
    road_name: str
    distance_km: float
    travel_time_seconds: float
    travel_time_minutes: float
    estimated_speed_kmh: Optional[float] = None
    is_valid_transition: bool = True
    is_inferred: bool = False
    speed_status: str = "NORMAL" # NORMAL, SPEEDING, IMPOSSIBLE, DELAYED

class TripSession(BaseModel):
    trip_id: str
    start_time: datetime
    end_time: datetime
    origin_camera: str
    destination_camera: str
    total_distance_km: float
    total_duration_minutes: float
    average_speed_kmh: Optional[float] = None
    nodes: List[TrajectoryNode]
    edges: List[TrajectoryEdge]
    route_summary: str # e.g. "CAM_A → CAM_B → CAM_D"
    has_anomalies: bool = False
    anomalies: List[str] = []

class TrajectoryResponse(BaseModel):
    plate_number: str
    vehicle_id: str
    vehicle_type: str
    total_detections: int
    trips: List[TripSession]
