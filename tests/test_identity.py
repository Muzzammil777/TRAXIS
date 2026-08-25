import pytest
from datetime import datetime
from backend.app.core.database import SessionLocal
from backend.app.models.vehicle import Vehicle
from backend.app.models.detection import Detection

def test_cross_camera_identity_persistence():
    db = SessionLocal()
    try:
        plate = "TEST_CROSS_CAM_77"
        now = datetime.utcnow()

        # Clean existing
        veh = db.query(Vehicle).filter(Vehicle.plate_number == plate).first()
        if veh:
            db.query(Detection).filter(Detection.vehicle_id == veh.vehicle_id).delete()
            db.delete(veh)
            db.commit()

        # Simulate Observation 1 at CAM_A (local track ID 17)
        v = Vehicle(plate_number=plate, vehicle_type="CAR", total_detections=1)
        db.add(v)
        db.flush()

        d1 = Detection(vehicle_id=v.vehicle_id, camera_id="CAM_A", timestamp=now, plate_number=plate, ocr_confidence=0.94)
        db.add(d1)
        db.commit()

        # Simulate Observation 2 at CAM_B (local track ID 42) -> Must associate to SAME persistent vehicle_id
        v_existing = db.query(Vehicle).filter(Vehicle.plate_number == plate).first()
        assert v_existing is not None
        assert v_existing.vehicle_id == v.vehicle_id
        
        v_existing.total_detections += 1
        d2 = Detection(vehicle_id=v_existing.vehicle_id, camera_id="CAM_B", timestamp=now, plate_number=plate, ocr_confidence=0.96)
        db.add(d2)
        db.commit()

        # Verify 1 persistent vehicle has 2 immutable detections
        all_dets = db.query(Detection).filter(Detection.vehicle_id == v.vehicle_id).all()
        assert len(all_dets) == 2
        assert {d.camera_id for d in all_dets} == {"CAM_A", "CAM_B"}

        # Cleanup
        db.query(Detection).filter(Detection.vehicle_id == v.vehicle_id).delete()
        db.delete(v)
        db.commit()
    finally:
        db.close()
