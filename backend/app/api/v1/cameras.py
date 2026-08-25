from typing import List
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.models.camera import Camera
from backend.app.schemas.camera import CameraCreate, CameraUpdate, CameraResponse
from backend.app.ai_pipeline.pipeline_manager import pipeline_manager
from backend.app.core.road_graph import road_graph

router = APIRouter(prefix="/cameras", tags=["Cameras"])

@router.get("", response_model=List[CameraResponse])
def get_all_cameras(db: Session = Depends(get_db)):
    """Retrieves all registered camera nodes."""
    return db.query(Camera).all()

@router.get("/{camera_id}", response_model=CameraResponse)
def get_camera_by_id(camera_id: str, db: Session = Depends(get_db)):
    """Retrieves single camera metadata by ID."""
    cam = db.query(Camera).filter(Camera.camera_id == camera_id).first()
    if not cam:
        raise HTTPException(status_code=404, detail="Camera not found")
    return cam

@router.post("", response_model=CameraResponse)
def register_camera(camera_in: CameraCreate, db: Session = Depends(get_db)):
    """Registers a new camera node and initializes its video stream reader."""
    existing = db.query(Camera).filter(Camera.camera_id == camera_in.camera_id).first()
    if existing:
        raise HTTPException(status_code=400, detail="Camera ID already exists")

    cam = Camera(**camera_in.model_dump())
    db.add(cam)
    db.commit()
    db.refresh(cam)

    # Sync with Road Graph & Pipeline Manager
    road_graph.sync_from_db(db)
    pipeline_manager.register_camera(cam.camera_id, cam.stream_url, cam.stream_type)

    return cam

@router.put("/{camera_id}", response_model=CameraResponse)
def update_camera(camera_id: str, camera_update: CameraUpdate, db: Session = Depends(get_db)):
    """Updates camera configuration or video stream source."""
    cam = db.query(Camera).filter(Camera.camera_id == camera_id).first()
    if not cam:
        raise HTTPException(status_code=404, detail="Camera not found")

    update_data = camera_update.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(cam, field, value)

    if "stream_url" in update_data and update_data["stream_url"]:
        cam.status = "ACTIVE"

    db.commit()
    db.refresh(cam)

    road_graph.sync_from_db(db)
    if "stream_url" in update_data or "stream_type" in update_data or "status" in update_data:
        pipeline_manager.register_camera(cam.camera_id, cam.stream_url, cam.stream_type)

    return cam

@router.post("/{camera_id}/test")
def test_camera_connection(camera_id: str, db: Session = Depends(get_db)):
    """Tests connectivity to the camera stream."""
    cam = db.query(Camera).filter(Camera.camera_id == camera_id).first()
    if not cam:
        raise HTTPException(status_code=404, detail="Camera not found")

    reader = pipeline_manager.streams.get(camera_id)
    if not reader:
        pipeline_manager.register_camera(cam.camera_id, cam.stream_url, cam.stream_type)
        reader = pipeline_manager.streams.get(camera_id)

    if reader:
        has_frame, _, meta = reader.get_latest_frame()
        return {
            "camera_id": camera_id,
            "connected": meta.get("is_connected", False),
            "fps": meta.get("fps_actual", 0.0),
            "has_frame": has_frame,
            "stream_url": cam.stream_url,
            "status": cam.status
        }
    return {"camera_id": camera_id, "connected": False, "error": "Stream not registered"}
