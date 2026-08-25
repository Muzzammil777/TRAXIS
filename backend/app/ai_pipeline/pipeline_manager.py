import os
import cv2
import time
import uuid
import asyncio
import logging
import threading
from typing import Dict, Optional, List, Any
from datetime import datetime
import numpy as np

from backend.app.core.config import settings
from backend.app.core.database import SessionLocal
from backend.app.core.websocket_manager import ws_manager
from backend.app.models.camera import Camera
from backend.app.models.vehicle import Vehicle
from backend.app.models.detection import Detection
from backend.app.models.blacklist import Blacklist
from backend.app.models.alert import Alert

from backend.app.ai_pipeline.camera_stream import CameraStreamReader
from backend.app.ai_pipeline.vehicle_detector import VehicleDetector
from backend.app.ai_pipeline.plate_detector import PlateDetector
from backend.app.ai_pipeline.preprocessor import PlatePreprocessor
from backend.app.ai_pipeline.ocr_engine import OCREngine
from backend.app.ai_pipeline.validator import PlateValidator

logger = logging.getLogger("TRAXIS.PipelineManager")

class PipelineManager:
    """Central orchestrator managing multi-camera ingestion, AI processing, validation, and storage."""

    def __init__(self):
        self.vehicle_detector = VehicleDetector(model_path=settings.YOLO_VEHICLE_MODEL)
        self.plate_detector = PlateDetector(model_path=settings.YOLO_PLATE_MODEL)
        self.preprocessor = PlatePreprocessor()
        self.ocr_engine = OCREngine()
        self.validator = PlateValidator(min_confidence=0.35, debounce_sec=4.0)
        
        self.streams: Dict[str, CameraStreamReader] = {}
        self.worker_threads: Dict[str, threading.Thread] = {}
        self.running = False
        self.loop: Optional[asyncio.AbstractEventLoop] = None
        self.recent_detections: List[Dict[str, Any]] = []

    def set_event_loop(self, loop: asyncio.AbstractEventLoop):
        self.loop = loop

    def initialize_cameras(self):
        """Loads registered cameras from DB and initializes stream readers."""
        db = SessionLocal()
        try:
            cameras = db.query(Camera).all()
            if not cameras:
                logger.info("Seeding default 4 cameras into database...")
                for cam_info in settings.DEFAULT_CAMERAS:
                    cam = Camera(**cam_info)
                    db.add(cam)
                db.commit()
                cameras = db.query(Camera).all()

            for cam in cameras:
                self.register_camera(cam.camera_id, cam.stream_url, cam.stream_type)
        except Exception as e:
            logger.error(f"Error initializing cameras: {e}")
        finally:
            db.close()

    def register_camera(self, camera_id: str, stream_url: str, stream_type: str = "SMARTPHONE_IP"):
        """Registers and starts a new camera stream reader."""
        if camera_id in self.streams:
            self.streams[camera_id].stop()

        reader = CameraStreamReader(
            camera_id=camera_id,
            stream_url=stream_url,
            stream_type=stream_type,
            fps_target=12
        )
        self.streams[camera_id] = reader
        logger.info(f"Registered camera stream: {camera_id} -> {stream_url} ({stream_type})")

        if self.running:
            reader.start()
            if camera_id not in self.worker_threads or not self.worker_threads[camera_id].is_alive():
                thread = threading.Thread(target=self._process_camera_worker, args=(camera_id,), daemon=True)
                self.worker_threads[camera_id] = thread
                thread.start()
                logger.info(f"Started live worker thread for camera: {camera_id}")

    def start(self):
        """Starts all camera readers and processing worker threads."""
        if self.running:
            return
        self.running = True

        for cam_id, reader in self.streams.items():
            reader.start()
            thread = threading.Thread(target=self._process_camera_worker, args=(cam_id,), daemon=True)
            self.worker_threads[cam_id] = thread
            thread.start()
            logger.info(f"Started worker thread for camera: {cam_id}")

    def stop(self):
        """Stops all camera readers and processing threads."""
        self.running = False
        for cam_id, reader in self.streams.items():
            reader.stop()
        self.streams.clear()
        self.worker_threads.clear()
        logger.info("PipelineManager stopped.")

    def _process_camera_worker(self, camera_id: str):
        """Continuous AI inference worker loop for a single camera node with dual-path vehicle & direct plate detection."""
        reader = self.streams.get(camera_id)
        if not reader:
            return

        frame_counter = 0

        while self.running:
            has_frame, frame, metadata = reader.get_latest_frame()
            if not has_frame or frame is None or metadata.get("is_standby", False):
                time.sleep(0.1)
                continue

            frame_counter += 1
            if frame_counter % 2 != 0:
                time.sleep(0.02)
                continue

            try:
                # Resize large frames (e.g. 1080p) for high-speed AI inference
                h, w = frame.shape[:2]
                if w > 960:
                    scale = 960.0 / float(w)
                    inf_frame = cv2.resize(frame, (960, int(h * scale)), interpolation=cv2.INTER_AREA)
                else:
                    inf_frame = frame

                # 1. Vehicle Detection & Local Tracking
                tracked_vehicles = self.vehicle_detector.detect_and_track(inf_frame, camera_id)

                candidates_to_ocr = []
                if tracked_vehicles:
                    for veh in tracked_vehicles:
                        candidates_to_ocr.append((veh["track_id"], veh["vehicle_type"], veh["vehicle_crop"]))
                else:
                    # Fallback for direct plate viewing or desk test
                    candidates_to_ocr.append((101, "CAR", inf_frame))

                # 2. Process each candidate for license plate detection & OCR
                for track_id, v_type, crop_img in candidates_to_ocr:
                    if crop_img is None or crop_img.size == 0:
                        continue

                    # Preprocess crop
                    enh_gray, _ = self.preprocessor.preprocess(crop_img)

                    # Recognize Plate Text
                    raw_text, ocr_conf, char_details = self.ocr_engine.recognize_plate(crop_img, enh_gray)

                    if not raw_text or len(raw_text) < 5 or ocr_conf < 0.35:
                        continue

                    # Crop the isolated plate region from character bounding boxes if available
                    plate_crop_final = crop_img
                    if char_details:
                        all_xs = [pt[0] for cd in char_details for pt in cd["bbox"]]
                        all_ys = [pt[1] for cd in char_details for pt in cd["bbox"]]
                        if all_xs and all_ys:
                            cw, ch = crop_img.shape[1], crop_img.shape[0]
                            bx1, by1, bx2, by2 = min(all_xs), min(all_ys), max(all_xs), max(all_ys)
                            pad_w = int((bx2 - bx1) * 0.15)
                            pad_h = int((by2 - by1) * 0.15)
                            px1 = max(0, bx1 - pad_w)
                            py1 = max(0, by1 - pad_h)
                            px2 = min(cw, bx2 + pad_w)
                            py2 = min(ch, by2 + pad_h)
                            if (px2 - px1) > 20 and (py2 - py1) > 10:
                                plate_crop_final = crop_img[py1:py2, px1:px2].copy()

                    # Save crop snapshot
                    crop_id = str(uuid.uuid4())[:8]
                    crop_filename = f"{camera_id}_{track_id}_{crop_id}.jpg"
                    crop_path = os.path.join(settings.CROPS_DIR, crop_filename)
                    cv2.imwrite(crop_path, plate_crop_final)

                    # Validate and Debounce
                    validated_event = self.validator.add_observation(
                        camera_id=camera_id,
                        local_track_id=track_id,
                        raw_plate=raw_text,
                        ocr_confidence=ocr_conf,
                        plate_confidence=0.85,
                        plate_crop_path=f"/crops/{crop_filename}",
                        vehicle_type=v_type
                    )

                    if validated_event:
                        self._handle_validated_detection(validated_event, frame)

            except Exception as e:
                logger.error(f"[{camera_id}] Error in worker pipeline: {e}")

            time.sleep(0.04)

    def _handle_validated_detection(self, event: Dict[str, Any], frame: np.ndarray):
        """Persists validated detection, updates vehicle identity, checks blacklist, and broadcasts real-time events."""
        db = SessionLocal()
        try:
            plate_num = event["plate_number"]
            cam_id = event["camera_id"]
            now = datetime.utcnow()

            # 1. Look up or create persistent vehicle identity
            vehicle = db.query(Vehicle).filter(Vehicle.plate_number == plate_num).first()
            if vehicle:
                vehicle.last_seen_at = now
                vehicle.total_detections += 1
                if event["vehicle_type"] != "UNKNOWN":
                    vehicle.vehicle_type = event["vehicle_type"]
            else:
                vehicle = Vehicle(
                    plate_number=plate_num,
                    vehicle_type=event["vehicle_type"],
                    first_seen_at=now,
                    last_seen_at=now,
                    total_detections=1
                )
                db.add(vehicle)
                db.flush()

            # 2. Insert immutable detection record
            detection = Detection(
                vehicle_id=vehicle.vehicle_id,
                camera_id=cam_id,
                timestamp=now,
                plate_number=plate_num,
                ocr_confidence=event["ocr_confidence"],
                vehicle_type=event["vehicle_type"],
                plate_crop_path=event["plate_crop_path"],
                image_path=event.get("image_path"),
                direction="FORWARD"
            )
            db.add(detection)
            db.flush()

            # 3. Check Blacklist
            blacklist_item = db.query(Blacklist).filter(
                Blacklist.plate_number == plate_num,
                Blacklist.status == "ACTIVE"
            ).first()

            alert_payload = None
            if blacklist_item:
                alert = Alert(
                    alert_type="BLACKLIST_HIT",
                    plate_number=plate_num,
                    camera_id=cam_id,
                    detection_id=detection.detection_id,
                    timestamp=now,
                    confidence=event["ocr_confidence"],
                    details=f"Flagged Plate: {blacklist_item.reason} (Severity: {blacklist_item.severity})",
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
                    "severity": blacklist_item.severity,
                    "plate_crop_path": event["plate_crop_path"]
                }
                logger.warning(f"🚨 BLACKLIST HIT: {plate_num} at {cam_id} ({blacklist_item.reason})")

            db.commit()

            # 4. Prepare Broadcast Payload
            cam = db.query(Camera).filter(Camera.camera_id == cam_id).first()
            det_payload = {
                "detection_id": detection.detection_id,
                "vehicle_id": vehicle.vehicle_id,
                "plate_number": plate_num,
                "camera_id": cam_id,
                "camera_name": cam.camera_name if cam else cam_id,
                "location_name": cam.location_name if cam else "",
                "latitude": cam.latitude if cam else 0.0,
                "longitude": cam.longitude if cam else 0.0,
                "timestamp": now.isoformat(),
                "ocr_confidence": event["ocr_confidence"],
                "vehicle_type": event["vehicle_type"],
                "plate_crop_path": event["plate_crop_path"]
            }

            self.recent_detections.insert(0, det_payload)
            if len(self.recent_detections) > 50:
                self.recent_detections.pop()

            logger.info(f"[{cam_id}] 📡 Broadcasted live detection: {plate_num} ({event['vehicle_type']})")

            # Schedule async WebSocket broadcast if loop exists
            if self.loop and self.loop.is_running():
                asyncio.run_coroutine_threadsafe(
                    ws_manager.broadcast("detections", {"type": "NEW_DETECTION", "data": det_payload}),
                    self.loop
                )
                if alert_payload:
                    asyncio.run_coroutine_threadsafe(
                        ws_manager.broadcast("alerts", {"type": "NEW_ALERT", "data": alert_payload}),
                        self.loop
                    )

        except Exception as e:
            db.rollback()
            logger.error(f"Error persisting validated detection: {e}")
        finally:
            db.close()

pipeline_manager = PipelineManager()
