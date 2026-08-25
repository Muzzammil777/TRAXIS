import logging
from datetime import datetime, timedelta
from collections import defaultdict, Counter
from typing import Dict, List, Any
from sqlalchemy.orm import Session
from sqlalchemy import func

from backend.app.core.road_graph import road_graph
from backend.app.models.camera import Camera
from backend.app.models.vehicle import Vehicle
from backend.app.models.detection import Detection
from backend.app.schemas.analytics import (
    HourlyVolume, CameraVolume, RouteUsage, ODMatrixCell,
    CongestionMetric, VehicleComposition, HeatmapPoint, MacroAnalyticsResponse
)

logger = logging.getLogger("TRAXIS.AnalyticsService")

class AnalyticsService:
    """Computes city-wide urban traffic flow, route usage, OD matrix, congestion, and heatmaps."""

    def get_macro_analytics(self, db: Session) -> MacroAnalyticsResponse:
        now = datetime.utcnow()
        today_start = datetime(now.year, now.month, now.day)

        # 1. Total counts today
        total_detections_today = db.query(Detection).filter(Detection.timestamp >= today_start).count()
        unique_vehicles_today = db.query(Vehicle).filter(Vehicle.last_seen_at >= today_start).count()
        active_cameras_count = db.query(Camera).filter(Camera.status == "ACTIVE").count()

        # Cameras cache
        cameras = {c.camera_id: c for c in db.query(Camera).all()}

        # 2. Hourly Trends (24 hours)
        hourly_counts = defaultdict(int)
        dets_today = db.query(Detection.timestamp).filter(Detection.timestamp >= today_start).all()
        for (ts,) in dets_today:
            hr_str = ts.strftime("%H:00")
            hourly_counts[hr_str] += 1

        hourly_trends = []
        for hr in range(24):
            hr_key = f"{hr:02d}:00"
            hourly_trends.append(HourlyVolume(hour=hr_key, count=hourly_counts[hr_key]))

        # 3. Camera Volumes
        cam_vol_query = db.query(
            Detection.camera_id, func.count(Detection.detection_id)
        ).group_by(Detection.camera_id).all()

        cam_vol_map = {cid: cnt for cid, cnt in cam_vol_query}
        camera_volumes = []
        for cid, cam in cameras.items():
            camera_volumes.append(CameraVolume(
                camera_id=cid,
                camera_name=cam.camera_name,
                count=cam_vol_map.get(cid, 0)
            ))

        # 4. Route Usage, OD Matrix, and Travel Times
        # Fetch all vehicles with multiple detections
        all_vehicles = db.query(Vehicle).all()
        route_counter = Counter()
        route_times = defaultdict(list)
        od_counter = Counter()

        for veh in all_vehicles:
            v_dets = db.query(Detection).filter(
                Detection.vehicle_id == veh.vehicle_id
            ).order_by(Detection.timestamp.asc()).all()

            if len(v_dets) >= 2:
                # OD Matrix (Origin = first detection, Destination = last detection of session)
                origin = v_dets[0].camera_id
                dest = v_dets[-1].camera_id
                if origin != dest:
                    od_counter[(origin, dest)] += 1

                # Consecutive transitions for route usage
                for i in range(len(v_dets) - 1):
                    u = v_dets[i].camera_id
                    v = v_dets[i + 1].camera_id
                    if u != v:
                        dt_min = (v_dets[i + 1].timestamp - v_dets[i].timestamp).total_seconds() / 60.0
                        if dt_min <= 120.0: # Filter out multi-day pauses
                            route_counter[(u, v)] += 1
                            route_times[(u, v)].append(dt_min)

        # Build Route Usage list
        route_usages = []
        for (u, v), count in route_counter.most_common(10):
            cam_u = cameras.get(u)
            cam_v = cameras.get(v)
            times = route_times.get((u, v), [])
            avg_time = round(sum(times) / len(times), 1) if times else None
            
            # Estimated corridor speed
            edge = road_graph.get_edge_data(u, v)
            dist_km = edge.get("distance_km", 3.0) if edge else 3.0
            avg_speed = round(dist_km / (avg_time / 60.0), 1) if avg_time and avg_time > 0 else None

            route_usages.append(RouteUsage(
                from_camera=u,
                to_camera=v,
                from_name=cam_u.camera_name if cam_u else u,
                to_name=cam_v.camera_name if cam_v else v,
                count=count,
                avg_speed_kmh=avg_speed,
                avg_travel_time_min=avg_time
            ))

        # Build OD Matrix
        od_matrix = []
        for (orig, dest), count in od_counter.most_common(15):
            c_orig = cameras.get(orig)
            c_dest = cameras.get(dest)
            od_matrix.append(ODMatrixCell(
                origin=orig,
                origin_name=c_orig.camera_name if c_orig else orig,
                destination=dest,
                destination_name=c_dest.camera_name if c_dest else dest,
                trip_count=count
            ))

        # 5. Congestion Model (Travel Time Ratio = Observed / Expected)
        congestion_indicators = []
        corridors = [
            ("CAM_A", "CAM_B", "Karur Bypass Road", 5.5),
            ("CAM_B", "CAM_D", "Kovai Main Road", 4.0),
            ("CAM_B", "CAM_C", "Salem-Karur-Dindigul Road", 8.0),
            ("CAM_C", "CAM_D", "Thanthonimalai Link Road", 6.5)
        ]
        for u, v, road_name, exp_min in corridors:
            obs_list = route_times.get((u, v), []) + route_times.get((v, u), [])
            vol = route_counter.get((u, v), 0) + route_counter.get((v, u), 0)
            
            if obs_list:
                obs_min = round(sum(obs_list) / len(obs_list), 1)
            else:
                obs_min = exp_min

            ttr = round(obs_min / exp_min, 2)
            if ttr <= 1.15:
                cong_level = "LOW"
            elif ttr <= 1.45:
                cong_level = "MODERATE"
            elif ttr <= 1.85:
                cong_level = "HEAVY"
            else:
                cong_level = "SEVERE"

            congestion_indicators.append(CongestionMetric(
                corridor=f"{u} ↔ {v}",
                road_name=road_name,
                observed_time_min=obs_min,
                expected_time_min=exp_min,
                travel_time_ratio=ttr,
                congestion_level=cong_level,
                vehicle_count=vol
            ))

        # 6. Vehicle Composition
        type_counts = Counter()
        for veh in all_vehicles:
            type_counts[veh.vehicle_type or "CAR"] += 1
        
        total_veh = max(1, sum(type_counts.values()))
        vehicle_composition = []
        for v_type, count in type_counts.items():
            vehicle_composition.append(VehicleComposition(
                vehicle_type=v_type,
                count=count,
                percentage=round((count / total_veh) * 100, 1)
            ))

        # 7. Spatial Heatmap Points
        heatmap_data = []
        max_vol = max(1, max(cam_vol_map.values())) if cam_vol_map else 1
        for cid, cam in cameras.items():
            vol = cam_vol_map.get(cid, 0)
            intensity = round(min(1.0, 0.2 + (vol / max_vol) * 0.8), 2)
            heatmap_data.append(HeatmapPoint(
                latitude=cam.latitude,
                longitude=cam.longitude,
                intensity=intensity,
                location_name=cam.location_name
            ))

        return MacroAnalyticsResponse(
            total_detections_today=total_detections_today,
            unique_vehicles_today=unique_vehicles_today,
            active_cameras_count=active_cameras_count,
            hourly_trends=hourly_trends,
            camera_volumes=camera_volumes,
            route_usages=route_usages,
            od_matrix=od_matrix,
            congestion_indicators=congestion_indicators,
            vehicle_composition=vehicle_composition,
            heatmap_data=heatmap_data
        )

analytics_service = AnalyticsService()
