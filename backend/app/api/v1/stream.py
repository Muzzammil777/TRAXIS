import cv2
import time
import asyncio
from datetime import datetime, timedelta
from fastapi import APIRouter, HTTPException, Depends
from fastapi.responses import StreamingResponse, Response
from sqlalchemy.orm import Session

from backend.app.core.database import get_db, SessionLocal
from backend.app.ai_pipeline.pipeline_manager import pipeline_manager
from backend.app.models.camera import Camera
from backend.app.models.vehicle import Vehicle
from backend.app.models.detection import Detection
from backend.app.models.blacklist import Blacklist
from backend.app.models.alert import Alert
from backend.app.core.websocket_manager import ws_manager

router = APIRouter(prefix="/stream", tags=["Stream"])

def generate_camera_mjpeg(camera_id: str):
    """Generator yielding JPEG frames formatted for multipart MJPEG video streaming."""
    reader = pipeline_manager.streams.get(camera_id)
    
    # Fallback blank frame with camera info if not streaming
    blank = cv2.imread("data/crops/fallback.jpg") if False else None

    while True:
        if reader is not None:
            has_frame, frame, meta = reader.get_latest_frame()
            if has_frame and frame is not None:
                # Add on-screen HUD overlay with camera info & timestamp
                hud_frame = frame.copy()
                ts_str = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC")
                cv2.putText(hud_frame, f"TRAXIS LIVE: {camera_id}", (15, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
                cv2.putText(hud_frame, ts_str, (15, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
                
                ret, buffer = cv2.imencode('.jpg', hud_frame, [int(cv2.IMWRITE_JPEG_QUALITY), 75])
                if ret:
                    yield (b'--frame\r\n'
                           b'Content-Type: image/jpeg\r\n\r\n' + buffer.tobytes() + b'\r\n')
            else:
                # Render standby frame
                standby = cv2.imencode('.jpg', _create_standby_frame(camera_id))[1]
                yield (b'--frame\r\n'
                       b'Content-Type: image/jpeg\r\n\r\n' + standby.tobytes() + b'\r\n')
        else:
            standby = cv2.imencode('.jpg', _create_standby_frame(camera_id))[1]
            yield (b'--frame\r\n'
                   b'Content-Type: image/jpeg\r\n\r\n' + standby.tobytes() + b'\r\n')
        
        time.sleep(0.08) # ~12 FPS

def _create_standby_frame(camera_id: str):
    import numpy as np
    img = np.zeros((360, 640, 3), dtype=np.uint8)
    img[:] = (20, 24, 35) # Dark slate
    cv2.putText(img, f"TRAXIS CAMERA: {camera_id}", (50, 150), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (100, 200, 255), 2)
    cv2.putText(img, "STANDBY / CONNECTING STREAM...", (50, 200), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (180, 180, 180), 1)
    cv2.putText(img, datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC"), (50, 240), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 128), 1)
    return img

@router.get("/{camera_id}/feed")
def get_live_mjpeg_feed(camera_id: str):
    """Streams live MJPEG video for the given camera ID."""
    return StreamingResponse(
        generate_camera_mjpeg(camera_id),
        media_type="multipart/x-mixed-replace; boundary=frame"
    )

@router.get("/{camera_id}/snapshot")
def get_snapshot(camera_id: str):
    """Returns single JPEG snapshot."""
    reader = pipeline_manager.streams.get(camera_id)
    if reader:
        has_frame, frame, _ = reader.get_latest_frame()
        if has_frame and frame is not None:
            ret, buffer = cv2.imencode('.jpg', frame)
            if ret:
                return Response(content=buffer.tobytes(), media_type="image/jpeg")
    
    standby = cv2.imencode('.jpg', _create_standby_frame(camera_id))[1]
    return Response(content=standby.tobytes(), media_type="image/jpeg")

@router.post("/simulate-demo-trip")
async def simulate_demo_trip(
    plate_number: str = "TN38AB1234",
    vehicle_type: str = "CAR",
    is_blacklisted: bool = False,
    db: Session = Depends(get_db)
):
    """
    Executes the official BEL multi-camera scenario demonstration:
    Passes vehicle through CAM_A -> CAM_B -> CAM_D (bypassing CAM_C).
    Reconstructs A -> B -> D on GIS map and triggers Blacklist alarm if flagged.
    """
    clean_plate = plate_number.replace(" ", "").upper()
    now = datetime.utcnow()

    # Step 1: Handle Blacklist flag
    if is_blacklisted:
        existing_bl = db.query(Blacklist).filter(Blacklist.plate_number == clean_plate).first()
        if not existing_bl:
            bl_entry = Blacklist(
                plate_number=clean_plate,
                reason="Flagged in Stolen Vehicle Database",
                severity="CRITICAL",
                status="ACTIVE"
            )
            db.add(bl_entry)
            db.commit()

    # Step 2: Ensure Vehicle Identity exists
    vehicle = db.query(Vehicle).filter(Vehicle.plate_number == clean_plate).first()
    if not vehicle:
        vehicle = Vehicle(
            plate_number=clean_plate,
            vehicle_type=vehicle_type,
            first_seen_at=now - timedelta(minutes=18),
            last_seen_at=now,
            total_detections=3
        )
        db.add(vehicle)
        db.flush()
    else:
        vehicle.last_seen_at = now
        vehicle.total_detections += 3

    # Step 3: Insert Detections for A (18m ago), B (11m ago), D (now)
    trip_points = [
        ("CAM_A", now - timedelta(minutes=18), 0.94),
        ("CAM_B", now - timedelta(minutes=11), 0.96),
        ("CAM_D", now, 0.95),
    ]

    inserted_dets = []
    alert_event = None

    for cam_id, t_stamp, ocr_c in trip_points:
        det = Detection(
            vehicle_id=vehicle.vehicle_id,
            camera_id=cam_id,
            timestamp=t_stamp,
            plate_number=clean_plate,
            ocr_confidence=ocr_c,
            vehicle_type=vehicle_type,
            plate_crop_path=None,
            direction="FORWARD"
        )
        db.add(det)
        db.flush()
        inserted_dets.append(det)

        # Broadcast live detection event
        cam = db.query(Camera).filter(Camera.camera_id == cam_id).first()
        det_data = {
            "detection_id": det.detection_id,
            "vehicle_id": vehicle.vehicle_id,
            "plate_number": clean_plate,
            "camera_id": cam_id,
            "camera_name": cam.camera_name if cam else cam_id,
            "location_name": cam.location_name if cam else "",
            "latitude": cam.latitude if cam else 0.0,
            "longitude": cam.longitude if cam else 0.0,
            "timestamp": t_stamp.isoformat(),
            "ocr_confidence": ocr_c,
            "vehicle_type": vehicle_type,
            "plate_crop_path": None
        }
        await ws_manager.broadcast("detections", {"type": "NEW_DETECTION", "data": det_data})

    # Step 4: If blacklisted, generate alert for detection at CAM_D
    if is_blacklisted:
        alert = Alert(
            alert_type="BLACKLIST_HIT",
            plate_number=clean_plate,
            camera_id="CAM_D",
            detection_id=inserted_dets[-1].detection_id,
            timestamp=now,
            confidence=0.95,
            details="CRITICAL: Stolen Vehicle Detected at Karur Central Checkpoint (CAM_D)",
            status="NEW"
        )
        db.add(alert)
        db.flush()
        alert_event = {
            "alert_id": alert.alert_id,
            "alert_type": alert.alert_type,
            "plate_number": clean_plate,
            "camera_id": "CAM_D",
            "timestamp": now.isoformat(),
            "confidence": 0.95,
            "details": alert.details,
            "severity": "CRITICAL"
        }
        await ws_manager.broadcast("alerts", {"type": "NEW_ALERT", "data": alert_event})

    db.commit()

    return {
        "status": "success",
        "message": f"Demonstration trajectory successfully created for {clean_plate} (A → B → D)",
        "plate_number": clean_plate,
        "trajectory": ["CAM_A", "CAM_B", "CAM_D"],
        "is_blacklisted": is_blacklisted,
        "alert_triggered": alert_event is not None
    }
