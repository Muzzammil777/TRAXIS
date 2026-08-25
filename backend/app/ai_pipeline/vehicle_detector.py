import cv2
import logging
import numpy as np
from typing import List, Dict, Any, Tuple, Optional
from ultralytics import YOLO
from backend.app.core.config import settings

logger = logging.getLogger("TRAXIS.VehicleDetector")

# Mapping COCO class IDs to TRAXIS Vehicle Types
COCO_VEHICLE_CLASSES = {
    2: "CAR",
    3: "MOTORCYCLE",
    5: "BUS",
    7: "TRUCK"
}

class SimpleTracker:
    """Lightweight IoU/Centroid tracker for multi-camera tracking when ByteTrack is unavailable."""
    def __init__(self, max_distance: float = 80.0, max_frames_lost: int = 15):
        self.next_id = 1
        self.tracks = {} # track_id -> {'centroid': (cx, cy), 'bbox': (x1, y1, x2, y2), 'lost': 0, 'type': str}
        self.max_distance = max_distance
        self.max_frames_lost = max_frames_lost

    def update(self, detections: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Updates tracks with new detections using nearest centroid matching."""
        updated_detections = []
        unmatched_dets = list(range(len(detections)))
        matched_track_ids = set()

        # Match existing tracks
        for track_id, t_info in list(self.tracks.items()):
            tx, ty = t_info['centroid']
            best_det_idx = None
            best_dist = self.max_distance

            for d_idx in unmatched_dets:
                det = detections[d_idx]
                x1, y1, x2, y2 = det['bbox']
                cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
                dist = np.hypot(cx - tx, cy - ty)
                if dist < best_dist:
                    best_dist = dist
                    best_det_idx = d_idx

            if best_det_idx is not None:
                det = detections[best_det_idx]
                x1, y1, x2, y2 = det['bbox']
                cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
                self.tracks[track_id] = {
                    'centroid': (cx, cy),
                    'bbox': (x1, y1, x2, y2),
                    'lost': 0,
                    'type': det['vehicle_type']
                }
                det['track_id'] = track_id
                updated_detections.append(det)
                unmatched_dets.remove(best_det_idx)
                matched_track_ids.add(track_id)
            else:
                t_info['lost'] += 1
                if t_info['lost'] > self.max_frames_lost:
                    del self.tracks[track_id]

        # Register new tracks for unmatched detections
        for d_idx in unmatched_dets:
            det = detections[d_idx]
            x1, y1, x2, y2 = det['bbox']
            cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
            new_id = self.next_id
            self.next_id += 1
            self.tracks[new_id] = {
                'centroid': (cx, cy),
                'bbox': (x1, y1, x2, y2),
                'lost': 0,
                'type': det['vehicle_type']
            }
            det['track_id'] = new_id
            updated_detections.append(det)

        return updated_detections

class VehicleDetector:
    """YOLOv8 vehicle detection and local tracking pipeline."""

    def __init__(self, model_path: str = "yolov8n.pt", conf_threshold: float = 0.35):
        self.model_path = model_path
        self.conf_threshold = conf_threshold
        self.model = None
        self.trackers: Dict[str, SimpleTracker] = {}
        self._load_model()

    def _load_model(self):
        try:
            logger.info(f"Loading YOLO Vehicle Detector: {self.model_path}")
            self.model = YOLO(self.model_path)
            logger.info("YOLO Vehicle Detector initialized.")
        except Exception as e:
            logger.error(f"Error loading YOLO model: {e}")
            self.model = None

    def get_tracker(self, camera_id: str) -> SimpleTracker:
        if camera_id not in self.trackers:
            self.trackers[camera_id] = SimpleTracker()
        return self.trackers[camera_id]

    def detect_and_track(self, frame: np.ndarray, camera_id: str) -> List[Dict[str, Any]]:
        """Runs detection and local tracking on a frame. Returns list of tracked vehicles."""
        if self.model is None or frame is None:
            return []

        h, w, _ = frame.shape
        raw_detections = []

        try:
            # Run Ultralytics inference
            results = self.model(frame, conf=self.conf_threshold, verbose=False)[0]

            for box in results.boxes:
                cls_id = int(box.cls[0].item())
                if cls_id in COCO_VEHICLE_CLASSES:
                    conf = float(box.conf[0].item())
                    x1, y1, x2, y2 = map(int, box.xyxy[0].tolist())
                    
                    # Clamp coordinates
                    x1, y1 = max(0, x1), max(0, y1)
                    x2, y2 = min(w, x2), min(h, y2)

                    # Filter out tiny artifacts
                    if (x2 - x1) < 40 or (y2 - y1) < 30:
                        continue

                    vehicle_crop = frame[y1:y2, x1:x2].copy()

                    raw_detections.append({
                        "vehicle_type": COCO_VEHICLE_CLASSES[cls_id],
                        "confidence": conf,
                        "bbox": (x1, y1, x2, y2),
                        "vehicle_crop": vehicle_crop
                    })

            # Update camera-local tracker
            tracker = self.get_tracker(camera_id)
            tracked_vehicles = tracker.update(raw_detections)
            return tracked_vehicles

        except Exception as e:
            logger.error(f"[{camera_id}] Error in vehicle detection: {e}")
            return []
