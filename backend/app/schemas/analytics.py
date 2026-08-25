from pydantic import BaseModel
from typing import List, Dict, Any, Optional

class HourlyVolume(BaseModel):
    hour: str
    count: int

class CameraVolume(BaseModel):
    camera_id: str
    camera_name: str
    count: int

class RouteUsage(BaseModel):
    from_camera: str
    to_camera: str
    from_name: str
    to_name: str
    count: int
    avg_speed_kmh: Optional[float] = None
    avg_travel_time_min: Optional[float] = None

class ODMatrixCell(BaseModel):
    origin: str
    origin_name: str
    destination: str
    destination_name: str
    trip_count: int

class CongestionMetric(BaseModel):
    corridor: str
    road_name: str
    observed_time_min: float
    expected_time_min: float
    travel_time_ratio: float # Observed / Expected
    congestion_level: str    # LOW, MODERATE, HEAVY, SEVERE
    vehicle_count: int

class VehicleComposition(BaseModel):
    vehicle_type: str
    count: int
    percentage: float

class HeatmapPoint(BaseModel):
    latitude: float
    longitude: float
    intensity: float
    location_name: str

class MacroAnalyticsResponse(BaseModel):
    total_detections_today: int
    unique_vehicles_today: int
    active_cameras_count: int
    hourly_trends: List[HourlyVolume]
    camera_volumes: List[CameraVolume]
    route_usages: List[RouteUsage]
    od_matrix: List[ODMatrixCell]
    congestion_indicators: List[CongestionMetric]
    vehicle_composition: List[VehicleComposition]
    heatmap_data: List[HeatmapPoint]
