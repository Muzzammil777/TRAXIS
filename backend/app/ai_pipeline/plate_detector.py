import cv2
import os
import logging
import numpy as np
from typing import Optional, Tuple, Dict, Any, List
from ultralytics import YOLO

logger = logging.getLogger("TRAXIS.PlateDetector")

class PlateDetector:
    """Detects and localizes license plates from vehicle crops or full camera frames."""

    def __init__(self, model_path: Optional[str] = None):
        self.model = None
        if model_path and os.path.exists(model_path):
            try:
                self.model = YOLO(model_path)
                logger.info(f"Loaded dedicated YOLO License Plate detector: {model_path}")
            except Exception as e:
                logger.warning(f"Failed to load YOLO plate detector: {e}. Falling back to morphology detector.")

    def detect_plate(self, image_crop: np.ndarray) -> Optional[Tuple[Tuple[int, int, int, int], float, np.ndarray]]:
        """
        Detects license plate in an image/vehicle crop.
        Returns: ((px1, py1, px2, py2), confidence, plate_crop) or None
        """
        if image_crop is None or image_crop.size == 0:
            return None

        vh, vw = image_crop.shape[:2]
        if vh < 20 or vw < 30:
            return None

        # 1. Try YOLO plate detector if available
        if self.model is not None:
            try:
                results = self.model(image_crop, conf=0.30, verbose=False)[0]
                if len(results.boxes) > 0:
                    best_box = max(results.boxes, key=lambda b: float(b.conf[0].item()))
                    conf = float(best_box.conf[0].item())
                    px1, py1, px2, py2 = map(int, best_box.xyxy[0].tolist())
                    
                    pad_w = int((px2 - px1) * 0.08)
                    pad_h = int((py2 - py1) * 0.08)
                    px1, py1 = max(0, px1 - pad_w), max(0, py1 - pad_h)
                    px2, py2 = min(vw, px2 + pad_w), min(vh, py2 + pad_h)

                    plate_crop = image_crop[py1:py2, px1:px2].copy()
                    return (px1, py1, px2, py2), conf, plate_crop
            except Exception as e:
                logger.debug(f"YOLO plate detector pass: {e}")

        # 2. High-precision Morphological & Contour Plate Localization
        return self._detect_plate_morphology(image_crop)

    def _detect_plate_morphology(self, image_crop: np.ndarray) -> Optional[Tuple[Tuple[int, int, int, int], float, np.ndarray]]:
        vh, vw = image_crop.shape[:2]
        
        # If image is already a close-up (aspect ratio 1.5 to 6.0 and reasonable size), use directly
        img_aspect = vw / float(max(1, vh))
        if 1.5 <= img_aspect <= 6.0 and vh <= 200:
            return (0, 0, vw, vh), 0.70, image_crop.copy()

        gray = cv2.cvtColor(image_crop, cv2.COLOR_BGR2GRAY)
        
        # Bilateral filter
        blurred = cv2.bilateralFilter(gray, 9, 75, 75)
        
        # Sobel vertical edge filter
        sobelx = cv2.Sobel(blurred, cv2.CV_8U, 1, 0, ksize=3)
        
        # Otsu thresholding
        _, thresh = cv2.threshold(sobelx, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        
        # Morphological closing
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (19, 3))
        closed = cv2.morphologyEx(thresh, cv2.MORPH_CLOSE, kernel)
        
        # Find contours
        contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        
        candidates = []
        for c in contours:
            x, y, w, h = cv2.boundingRect(c)
            aspect_ratio = w / float(max(1, h))
            area = w * h
            
            if (1.5 <= aspect_ratio <= 7.0) and (w >= 40 and h >= 12) and (area >= 600):
                # Score based on typical Indian plate aspect ratio (~3.0 to 4.5)
                score = 0.50 + (0.35 if 2.5 <= aspect_ratio <= 5.0 else 0.15)
                candidates.append(((x, y, x + w, y + h), score, area))

        if candidates:
            # Select candidate with best score and area
            candidates.sort(key=lambda item: item[1] * item[2], reverse=True)
            best_box, best_score, _ = candidates[0]
            
            px1, py1, px2, py2 = best_box
            pad_w = int((px2 - px1) * 0.08)
            pad_h = int((py2 - py1) * 0.08)
            px1, py1 = max(0, px1 - pad_w), max(0, py1 - pad_h)
            px2, py2 = min(vw, px2 + pad_w), min(vh, py2 + pad_h)

            plate_crop = image_crop[py1:py2, px1:px2].copy()
            return (px1, py1, px2, py2), best_score, plate_crop

        # If no specific rectangular contour was isolated, return full image crop with neutral confidence
        # so EasyOCR CRAFT text detector can locate words anywhere inside it
        return (0, 0, vw, vh), 0.50, image_crop.copy()
