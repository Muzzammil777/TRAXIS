from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import desc

from backend.app.core.database import get_db
from backend.app.models.vehicle import Vehicle
from backend.app.models.detection import Detection
from backend.app.models.camera import Camera
from backend.app.schemas.detection import VehicleResponse, VehicleDetailResponse, DetectionResponse

router = APIRouter(prefix="/vehicles", tags=["Vehicles"])

@router.get("", response_model=List[VehicleResponse])
def list_vehicles(
    query: Optional[str] = Query(None, description="Filter by plate number substring"),
    skip: int = 0,
    limit: int = 50,
    db: Session = Depends(get_db)
):
    """Lists all persistent vehicle identities with search and pagination."""
    q = db.query(Vehicle)
    if query:
        clean_q = query.replace(" ", "").upper()
        q = q.filter(Vehicle.plate_number.like(f"%{clean_q}%"))
    
    vehicles = q.order_by(desc(Vehicle.last_seen_at)).offset(skip).limit(limit).all()
    return vehicles

@router.get("/{plate_number}", response_model=VehicleDetailResponse)
def get_vehicle_by_plate(plate_number: str, db: Session = Depends(get_db)):
    """Retrieves full vehicle identity record and historical detection log."""
    clean_plate = plate_number.replace(" ", "").upper()
    vehicle = db.query(Vehicle).filter(Vehicle.plate_number == clean_plate).first()
    if not vehicle:
        raise HTTPException(status_code=404, detail="Vehicle identity not found")

    cameras = {c.camera_id: c for c in db.query(Camera).all()}
    
    dets = db.query(Detection).filter(
        Detection.vehicle_id == vehicle.vehicle_id
    ).order_by(desc(Detection.timestamp)).all()

    det_responses = []
    for d in dets:
        cam = cameras.get(d.camera_id)
        det_responses.append(DetectionResponse(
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

    return VehicleDetailResponse(
        vehicle_id=vehicle.vehicle_id,
        plate_number=vehicle.plate_number,
        vehicle_type=vehicle.vehicle_type,
        first_seen_at=vehicle.first_seen_at,
        last_seen_at=vehicle.last_seen_at,
        total_detections=vehicle.total_detections,
        detections=det_responses
    )
