export interface Camera {
  camera_id: string;
  camera_name: string;
  location_name: string;
  latitude: float;
  longitude: float;
  stream_url: string;
  stream_type: string;
  status: string;
  created_at: string;
  updated_at: string;
}

export type float = number;

export interface Detection {
  detection_id: string;
  vehicle_id: string;
  camera_id: string;
  timestamp: string;
  plate_number: string;
  ocr_confidence: number;
  vehicle_type: string;
  image_path?: string;
  plate_crop_path?: string;
  direction?: string;
  speed_kmh?: number;
  camera_name?: string;
  location_name?: string;
  latitude?: number;
  longitude?: number;
}

export interface Vehicle {
  vehicle_id: string;
  plate_number: string;
  vehicle_type: string;
  first_seen_at: string;
  last_seen_at: string;
  total_detections: number;
  detections?: Detection[];
}

export interface TrajectoryNode {
  camera_id: string;
  camera_name: string;
  location_name: string;
  latitude: number;
  longitude: number;
  timestamp: string;
  detection_id?: string;
  observation_type: 'OBSERVED' | 'INFERRED';
  ocr_confidence?: number;
  plate_crop_path?: string;
}

export interface TrajectoryEdge {
  from_camera: string;
  to_camera: string;
  road_name: string;
  distance_km: number;
  travel_time_seconds: number;
  travel_time_minutes: number;
  estimated_speed_kmh?: number;
  is_valid_transition: boolean;
  is_inferred: boolean;
  speed_status: 'NORMAL' | 'SPEEDING' | 'IMPOSSIBLE' | 'DELAYED';
}

export interface TripSession {
  trip_id: string;
  start_time: string;
  end_time: string;
  origin_camera: string;
  destination_camera: string;
  total_distance_km: number;
  total_duration_minutes: number;
  average_speed_kmh?: number;
  nodes: TrajectoryNode[];
  edges: TrajectoryEdge[];
  route_summary: string;
  has_anomalies: boolean;
  anomalies: string[];
}

export interface TrajectoryResponse {
  plate_number: string;
  vehicle_id: string;
  vehicle_type: string;
  total_detections: number;
  trips: TripSession[];
}

export interface HourlyVolume {
  hour: string;
  count: number;
}

export interface CameraVolume {
  camera_id: string;
  camera_name: string;
  count: number;
}

export interface RouteUsage {
  from_camera: string;
  to_camera: string;
  from_name: string;
  to_name: string;
  count: number;
  avg_speed_kmh?: number;
  avg_travel_time_min?: number;
}

export interface ODMatrixCell {
  origin: string;
  origin_name: string;
  destination: string;
  destination_name: string;
  trip_count: number;
}

export interface CongestionMetric {
  corridor: string;
  road_name: string;
  observed_time_min: number;
  expected_time_min: number;
  travel_time_ratio: number;
  congestion_level: 'LOW' | 'MODERATE' | 'HEAVY' | 'SEVERE';
  vehicle_count: number;
}

export interface VehicleComposition {
  vehicle_type: string;
  count: number;
  percentage: number;
}

export interface HeatmapPoint {
  latitude: number;
  longitude: number;
  intensity: number;
  location_name: string;
}

export interface MacroAnalytics {
  total_detections_today: number;
  unique_vehicles_today: number;
  active_cameras_count: number;
  hourly_trends: HourlyVolume[];
  camera_volumes: CameraVolume[];
  route_usages: RouteUsage[];
  od_matrix: ODMatrixCell[];
  congestion_indicators: CongestionMetric[];
  vehicle_composition: VehicleComposition[];
  heatmap_data: HeatmapPoint[];
}

export interface BlacklistEntry {
  blacklist_id: string;
  plate_number: string;
  reason: string;
  severity: 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL';
  status: 'ACTIVE' | 'RESOLVED' | 'ARCHIVED';
  created_at: string;
  notes?: string;
}

export interface AlertEntry {
  alert_id: string;
  alert_type: string;
  plate_number: string;
  camera_id: string;
  detection_id?: string;
  timestamp: string;
  confidence: number;
  details?: string;
  status: 'NEW' | 'ACKNOWLEDGED' | 'DISMISSED' | 'RESOLVED';
  camera_name?: string;
  location_name?: string;
  image_path?: string;
  plate_crop_path?: string;
}
