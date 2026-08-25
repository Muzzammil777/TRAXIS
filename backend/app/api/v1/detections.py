import uuid
import datetime
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import desc

from backend.app.core.database import get_db
from backend.app.models.detection import Detection
from backend.app.models.vehicle import Vehicle
from backend.app.models.camera import Camera
from backend.app.models.blacklist import Blacklist
from backend.app.models.alert import Alert
from backend.app.schemas.detection import DetectionResponse, DetectionBase
from backend.app.core.websocket_manager import ws_manager

router = APIRouter(prefix="/detections", tags=["Detections"])

@router.get("", response_model=List[DetectionResponse])
def list_detections(
    camera_id: Optional[str] = None,
    plate_number: Optional[str] = None,
    limit: int = 50,
    skip: int = 0,
    db: Session = Depends(get_db)
):
    """Lists raw immutable detection events with optional camera and plate filtering."""
    q = db.query(Detection)
    if camera_id:
        q = q.filter(Detection.camera_id == camera_id)
    if plate_number:
        clean = plate_number.replace(" ", "").upper()
        q = q.filter(Detection.plate_number.like(f"%{clean}%"))

    dets = q.order_by(desc(Detection.timestamp)).offset(skip).limit(limit).all()
    cameras = {c.camera_id: c for c in db.query(Camera).all()}

    results = []
    for d in dets:
        cam = cameras.get(d.camera_id)
        results.append(DetectionResponse(
            detection_id=d.detection_id,
            vehicle_id=d.vehicle_id,
            camera_id=d.camera_id,
            timestamp=d.timestamp,
            plate_number=d.plate_number,
            ocr_confidence=d.ocr_confidence,
            vehicle_type=d.vehicle_type,
            image_path=d.image_path,
            plate_crop_path=d.plate_crop_path,
            direction=d.direction,
            speed_kmh=d.speed_kmh,
            camera_name=cam.camera_name if cam else d.camera_id,
            location_name=cam.location_name if cam else "",
            latitude=cam.latitude if cam else 0.0,
            longitude=cam.longitude if cam else 0.0
        ))
    return results

@router.post("/inject", response_model=DetectionResponse)
async def inject_detection_event(payload: DetectionBase, db: Session = Depends(get_db)):
    """
    Simulates or injects a validated detection event (for testing, benchmarks, or multi-camera demo sequences).
    """
    clean_plate = payload.plate_number.replace(" ", "").upper()
    now = datetime.datetime.utcnow()

    # 1. Look up or create vehicle
    veh = db.query(Vehicle).filter(Vehicle.plate_number == clean_plate).first()
    if veh:
        veh.last_seen_at = now
        veh.total_detections += 1
        if payload.vehicle_type != "UNKNOWN":
            veh.vehicle_type = payload.vehicle_type
    else:
        veh = Vehicle(
            plate_number=clean_plate,
            vehicle_type=payload.vehicle_type,
            first_seen_at=now,
            last_seen_at=now,
            total_detections=1
        )
        db.add(veh)
        db.flush()

    # 2. Insert Detection
    det = Detection(
        vehicle_id=veh.vehicle_id,
        camera_id=payload.camera_id,
        timestamp=now,
        plate_number=clean_plate,
        ocr_confidence=payload.ocr_confidence,
        vehicle_type=payload.vehicle_type,
        plate_crop_path=payload.plate_crop_path,
        image_path=payload.image_path,
        direction=payload.direction or "FORWARD",
        speed_kmh=payload.speed_kmh
    )
    db.add(det)
    db.flush()

    # 3. Check Blacklist
    bl_entry = db.query(Blacklist).filter(
        Blacklist.plate_number == clean_plate,
        Blacklist.status == "ACTIVE"
    ).first()

    alert_payload = None
    if bl_entry:
        alert = Alert(
            alert_type="BLACKLIST_HIT",
            plate_number=clean_plate,
            camera_id=payload.camera_id,
            detection_id=det.detection_id,
            timestamp=now,
            confidence=payload.ocr_confidence,
            details=f"Flagged Plate: {bl_entry.reason} (Severity: {bl_entry.severity})",
            status="NEW"
        )
        db.add(alert)
        db.flush()
        alert_payload = {
            "alert_id": alert.alert_id,
            "alert_type": alert.alert_type,
            "plate_number": alert.plate_number,
            "camera_id": alert.camera_id,
            "timestamp": alert.timestamp.isoformat(),
            "confidence": alert.confidence,
            "details": alert.details,
            "severity": bl_entry.severity,
            "plate_crop_path": payload.plate_crop_path
        }

    db.commit()

    cam = db.query(Camera).filter(Camera.camera_id == payload.camera_id).first()
    res_det = DetectionResponse(
        detection_id=det.detection_id,
        vehicle_id=veh.vehicle_id,
        camera_id=det.camera_id,
        timestamp=det.timestamp,
        plate_number=det.plate_number,
        ocr_confidence=det.ocr_confidence,
        vehicle_type=det.vehicle_type,
        image_path=det.image_path,
        plate_crop_path=det.plate_crop_path,
        direction=det.direction,
        speed_kmh=det.speed_kmh,
        camera_name=cam.camera_name if cam else det.camera_id,
        location_name=cam.location_name if cam else "",
        latitude=cam.latitude if cam else 0.0,
        longitude=cam.longitude if cam else 0.0
    )

    # Broadcast via WebSockets
    await ws_manager.broadcast("detections", {"type": "NEW_DETECTION", "data": res_det.model_dump(mode="json")})
    if alert_payload:
        await ws_manager.broadcast("alerts", {"type": "NEW_ALERT", "data": alert_payload})

    return res_det
