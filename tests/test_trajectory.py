import pytest
from datetime import datetime, timedelta
from backend.app.core.road_graph import road_graph
from backend.app.core.database import SessionLocal
from backend.app.services.trajectory_service import trajectory_service
from backend.app.models.vehicle import Vehicle
from backend.app.models.detection import Detection

def test_road_network_graph_topology():
    # Verify 4 default nodes exist
    assert road_graph.has_node("CAM_A")
    assert road_graph.has_node("CAM_B")
    assert road_graph.has_node("CAM_C")
    assert road_graph.has_node("CAM_D")

    # Verify direct edges
    assert road_graph.has_direct_edge("CAM_A", "CAM_B")
    assert road_graph.has_direct_edge("CAM_B", "CAM_D")
    assert road_graph.has_direct_edge("CAM_B", "CAM_C")
    assert road_graph.has_direct_edge("CAM_C", "CAM_D")

    # Verify non-direct edge is resolved via shortest path
    path = road_graph.find_shortest_path("CAM_A", "CAM_D")
    assert path == ["CAM_A", "CAM_B", "CAM_D"]

def test_trajectory_reconstruction_and_speed_estimation():
    db = SessionLocal()
    try:
        # Create test vehicle
        test_plate = "TEST_TRAJ_01"
        now = datetime.utcnow()

        veh = db.query(Vehicle).filter(Vehicle.plate_number == test_plate).first()
        if veh:
            db.query(Detection).filter(Detection.vehicle_id == veh.vehicle_id).delete()
            db.delete(veh)
            db.commit()

        veh = Vehicle(plate_number=test_plate, vehicle_type="CAR", total_detections=3)
        db.add(veh)
        db.flush()

        # Detections: A (at t0), B (at t0 + 6 min), D (at t0 + 10 min)
        # Distance A->B = 3.2 km in 6 min => 32 km/h
        # Distance B->D = 2.0 km in 4 min => 30 km/h
        d1 = Detection(vehicle_id=veh.vehicle_id, camera_id="CAM_A", timestamp=now - timedelta(minutes=10), plate_number=test_plate, ocr_confidence=0.95)
        d2 = Detection(vehicle_id=veh.vehicle_id, camera_id="CAM_B", timestamp=now - timedelta(minutes=4), plate_number=test_plate, ocr_confidence=0.94)
        d3 = Detection(vehicle_id=veh.vehicle_id, camera_id="CAM_D", timestamp=now, plate_number=test_plate, ocr_confidence=0.96)
        db.add_all([d1, d2, d3])
        db.commit()

        # Reconstruct Trajectory
        traj = trajectory_service.get_vehicle_trajectory(db, test_plate)
        assert traj is not None
        assert traj.plate_number == test_plate
        assert len(traj.trips) == 1

        trip = traj.trips[0]
        assert trip.origin_camera == "CAM_A"
        assert trip.destination_camera == "CAM_D"
        assert len(trip.nodes) == 3
        assert len(trip.edges) == 2
        assert trip.route_summary == "CAM_A → CAM_B → CAM_D"
        assert trip.total_distance_km == pytest.approx(5.2, 0.1)
        assert trip.average_speed_kmh is not None

        # Clean up
        db.query(Detection).filter(Detection.vehicle_id == veh.vehicle_id).delete()
        db.delete(veh)
        db.commit()
    finally:
        db.close()
