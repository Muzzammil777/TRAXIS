import logging
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
from sqlalchemy.orm import Session
from sqlalchemy import desc

from backend.app.core.config import settings
from backend.app.core.road_graph import road_graph
from backend.app.models.vehicle import Vehicle
from backend.app.models.detection import Detection
from backend.app.models.camera import Camera
from backend.app.schemas.trajectory import (
    TrajectoryNode, TrajectoryEdge, TripSession, TrajectoryResponse
)

logger = logging.getLogger("TRAXIS.TrajectoryService")

class TrajectoryService:
    """Reconstructs chronological multi-camera trajectories and performs road-graph validation."""

    def get_vehicle_trajectory(self, db: Session, plate_number: str) -> Optional[TrajectoryResponse]:
        """Fetches all validated detections for a plate and reconstructs the road-aware trajectory."""
        # Normalize plate
        clean_plate = plate_number.replace(" ", "").upper()
        vehicle = db.query(Vehicle).filter(Vehicle.plate_number == clean_plate).first()
        if not vehicle:
            return None

        # Fetch all detections sorted chronologically
        detections = db.query(Detection).filter(
            Detection.vehicle_id == vehicle.vehicle_id
        ).order_by(Detection.timestamp.asc()).all()

        if not detections:
            return TrajectoryResponse(
                plate_number=clean_plate,
                vehicle_id=vehicle.vehicle_id,
                vehicle_type=vehicle.vehicle_type,
                total_detections=0,
                trips=[]
            )

        # Build Camera metadata cache
        cameras = {c.camera_id: c for c in db.query(Camera).all()}

        # 1. Group into contiguous trip sessions based on time gaps (> 3 hours = new trip)
        trip_sessions_raw = []
        current_trip_dets = [detections[0]]

        for i in range(1, len(detections)):
            prev_det = detections[i - 1]
            curr_det = detections[i]
            time_diff = (curr_det.timestamp - prev_det.timestamp).total_seconds() / 60.0 # minutes

            if time_diff > settings.TRIP_SESSION_TIMEOUT_MINUTES:
                trip_sessions_raw.append(current_trip_dets)
                current_trip_dets = [curr_det]
            else:
                current_trip_dets.append(curr_det)

        if current_trip_dets:
            trip_sessions_raw.append(current_trip_dets)

        # 2. Reconstruct each trip session
        reconstructed_trips = []
        for trip_idx, trip_dets in enumerate(trip_sessions_raw):
            trip_obj = self._reconstruct_single_trip(trip_dets, cameras, trip_idx + 1)
            reconstructed_trips.append(trip_obj)

        return TrajectoryResponse(
            plate_number=clean_plate,
            vehicle_id=vehicle.vehicle_id,
            vehicle_type=vehicle.vehicle_type,
            total_detections=len(detections),
            trips=reconstructed_trips
        )

    def _reconstruct_single_trip(
        self,
        dets: List[Detection],
        cameras: Dict[str, Camera],
        trip_num: int
    ) -> TripSession:
        """Reconstructs a single continuous trip session using Road Network Graph."""
        nodes: List[TrajectoryNode] = []
        edges: List[TrajectoryEdge] = []
        anomalies: List[str] = []

        total_distance = 0.0
        route_cam_names = []

        # Add first node
        first_det = dets[0]
        first_cam = cameras.get(first_det.camera_id)
        first_node = TrajectoryNode(
            camera_id=first_det.camera_id,
            camera_name=first_cam.camera_name if first_cam else first_det.camera_id,
            location_name=first_cam.location_name if first_cam else "",
            latitude=first_cam.latitude if first_cam else 0.0,
            longitude=first_cam.longitude if first_cam else 0.0,
            timestamp=first_det.timestamp,
            detection_id=first_det.detection_id,
            observation_type="OBSERVED",
            ocr_confidence=first_det.ocr_confidence,
            plate_crop_path=first_det.plate_crop_path
        )
        nodes.append(first_node)
        route_cam_names.append(first_node.camera_id)

        for i in range(len(dets) - 1):
            d_curr = dets[i]
            d_next = dets[i + 1]
            u = d_curr.camera_id
            v = d_next.camera_id
            t_curr = d_curr.timestamp
            t_next = d_next.timestamp

            dt_seconds = max(1.0, (t_next - t_curr).total_seconds())
            dt_minutes = dt_seconds / 60.0
            dt_hours = dt_seconds / 3600.0

            # Check road graph connection
            if road_graph.has_direct_edge(u, v):
                # Direct transition
                edge_data = road_graph.get_edge_data(u, v)
                dist_km = edge_data.get("distance_km", 2.0)
                road_name = edge_data.get("road_name", "Urban Arterial Road")
                exp_time_min = edge_data.get("expected_travel_time_min", 5.0)

                est_speed = round(dist_km / dt_hours, 1)
                total_distance += dist_km

                speed_status = "NORMAL"
                if est_speed > settings.IMPOSSIBLE_SPEED_KMH:
                    speed_status = "IMPOSSIBLE"
                    anomalies.append(f"Impossible estimated speed {est_speed} km/h between {u} and {v}")
                elif est_speed > settings.SPEED_ANOMALY_THRESHOLD_KMH:
                    speed_status = "SPEEDING"
                    anomalies.append(f"High speed anomaly {est_speed} km/h between {u} and {v}")
                elif dt_minutes > (exp_time_min * 4.0):
                    speed_status = "DELAYED"

                edges.append(TrajectoryEdge(
                    from_camera=u,
                    to_camera=v,
                    road_name=road_name,
                    distance_km=dist_km,
                    travel_time_seconds=round(dt_seconds, 1),
                    travel_time_minutes=round(dt_minutes, 1),
                    estimated_speed_kmh=est_speed,
                    is_valid_transition=True,
                    is_inferred=False,
                    speed_status=speed_status
                ))

            else:
                # Non-direct transition: Infer shortest path in road graph (e.g. A -> D via B)
                shortest_path = road_graph.find_shortest_path(u, v)
                if shortest_path and len(shortest_path) > 2:
                    # Path exists with intermediate inferred camera nodes
                    dist_km, exp_time_min, road_names = road_graph.get_path_metrics(shortest_path)
                    total_distance += dist_km
                    est_speed = round(dist_km / dt_hours, 1)

                    # Add inferred intermediate nodes
                    for mid_cam_id in shortest_path[1:-1]:
                        mid_cam = cameras.get(mid_cam_id)
                        nodes.append(TrajectoryNode(
                            camera_id=mid_cam_id,
                            camera_name=mid_cam.camera_name if mid_cam else mid_cam_id,
                            location_name=mid_cam.location_name if mid_cam else "",
                            latitude=mid_cam.latitude if mid_cam else 0.0,
                            longitude=mid_cam.longitude if mid_cam else 0.0,
                            timestamp=t_curr + (t_next - t_curr) / 2, # Interpolated timestamp
                            observation_type="INFERRED",
                            ocr_confidence=None,
                            plate_crop_path=None
                        ))
                        route_cam_names.append(f"{mid_cam_id} (Inferred)")

                    edges.append(TrajectoryEdge(
                        from_camera=u,
                        to_camera=v,
                        road_name=" → ".join(road_names),
                        distance_km=dist_km,
                        travel_time_seconds=round(dt_seconds, 1),
                        travel_time_minutes=round(dt_minutes, 1),
                        estimated_speed_kmh=est_speed,
                        is_valid_transition=True,
                        is_inferred=True,
                        speed_status="NORMAL" if est_speed <= settings.SPEED_ANOMALY_THRESHOLD_KMH else "SPEEDING"
                    ))
                else:
                    # Disconnected transition (Not valid in road graph)
                    anomalies.append(f"Invalid camera transition: {u} → {v} (No road network connection)")
                    edges.append(TrajectoryEdge(
                        from_camera=u,
                        to_camera=v,
                        road_name="Unknown / Disconnected Corridor",
                        distance_km=0.0,
                        travel_time_seconds=round(dt_seconds, 1),
                        travel_time_minutes=round(dt_minutes, 1),
                        estimated_speed_kmh=None,
                        is_valid_transition=False,
                        is_inferred=False,
                        speed_status="IMPOSSIBLE"
                    ))

            # Add next observed node
            next_cam = cameras.get(d_next.camera_id)
            nodes.append(TrajectoryNode(
                camera_id=d_next.camera_id,
                camera_name=next_cam.camera_name if next_cam else d_next.camera_id,
                location_name=next_cam.location_name if next_cam else "",
                latitude=next_cam.latitude if next_cam else 0.0,
                longitude=next_cam.longitude if next_cam else 0.0,
                timestamp=d_next.timestamp,
                detection_id=d_next.detection_id,
                observation_type="OBSERVED",
                ocr_confidence=d_next.ocr_confidence,
                plate_crop_path=d_next.plate_crop_path
            ))
            route_cam_names.append(d_next.camera_id)

        start_time = dets[0].timestamp
        end_time = dets[-1].timestamp
        total_duration_min = max(0.1, (end_time - start_time).total_seconds() / 60.0)
        avg_speed = round(total_distance / (total_duration_min / 60.0), 1) if total_duration_min > 0 and total_distance > 0 else None

        # Build clean route summary e.g. "CAM_A → CAM_B → CAM_D"
        seen_seq = []
        for n in nodes:
            name = n.camera_id if n.observation_type == "OBSERVED" else f"{n.camera_id}*"
            if not seen_seq or seen_seq[-1] != name:
                seen_seq.append(name)
        route_summary = " → ".join(seen_seq)

        return TripSession(
            trip_id=f"TRIP_{trip_num}_{dets[0].detection_id[:6]}",
            start_time=start_time,
            end_time=end_time,
            origin_camera=dets[0].camera_id,
            destination_camera=dets[-1].camera_id,
            total_distance_km=round(total_distance, 2),
            total_duration_minutes=round(total_duration_min, 1),
            average_speed_kmh=avg_speed,
            nodes=nodes,
            edges=edges,
            route_summary=route_summary,
            has_anomalies=len(anomalies) > 0,
            anomalies=anomalies
        )

trajectory_service = TrajectoryService()
