import PIL.Image
# Pillow 10+ compatibility monkey-patch for EasyOCR
if not hasattr(PIL.Image, 'ANTIALIAS'):
    PIL.Image.ANTIALIAS = PIL.Image.LANCZOS

import re
import cv2
import logging
import numpy as np
from typing import Tuple, List, Dict, Any, Optional
import easyocr
import torch

logger = logging.getLogger("TRAXIS.OCREngine")

class OCREngine:
    """High-precision OCR engine for Indian vehicle license plates with multi-line and spatial ordering."""

    def __init__(self, use_gpu: bool = True):
        self.gpu_available = torch.cuda.is_available() and use_gpu
        self.reader = None
        self._init_reader()

    def _init_reader(self):
        try:
            logger.info(f"Initializing EasyOCR Engine (GPU Enabled: {self.gpu_available})...")
            self.reader = easyocr.Reader(['en'], gpu=self.gpu_available, verbose=False)
            logger.info("EasyOCR Engine loaded successfully.")
        except Exception as e:
            logger.error(f"Failed to load EasyOCR: {e}. Trying CPU fallback...")
            try:
                self.reader = easyocr.Reader(['en'], gpu=False, verbose=False)
            except Exception as e2:
                logger.error(f"Fatal: Could not initialize EasyOCR on CPU: {e2}")
                self.reader = None

    def _clean_and_order_results(self, raw_results: list) -> Tuple[str, float, list]:
        """Orders OCR bounding boxes top-to-bottom and left-to-right for accurate multi-line concatenation."""
        if not raw_results:
            return "", 0.0, []

        def box_sort_key(item):
            bbox = item[0]
            cy = (bbox[0][1] + bbox[2][1]) / 2.0
            cx = (bbox[0][0] + bbox[2][0]) / 2.0
            row_bucket = int(cy / 30.0)
            return (row_bucket, cx)

        sorted_results = sorted(raw_results, key=box_sort_key)

        extracted_text_parts = []
        conf_scores = []
        char_details = []

        for bbox, text, conf in sorted_results:
            clean = re.sub(r"[^A-Za-z0-9]", "", str(text)).upper()
            if clean:
                extracted_text_parts.append(clean)
                conf_scores.append(float(conf))
                char_details.append({
                    "text": clean,
                    "confidence": round(float(conf), 3),
                    "bbox": [[int(p[0]), int(p[1])] for p in bbox]
                })

        combined_text = "".join(extracted_text_parts)
        avg_conf = float(np.mean(conf_scores)) if conf_scores else 0.0
        return combined_text, round(avg_conf, 3), char_details

    def recognize_plate(self, plate_crop: np.ndarray, enhanced_gray: Optional[np.ndarray] = None) -> Tuple[str, float, List[Dict[str, Any]]]:
        """
        Runs OCR on plate image or frame crop.
        Returns: (raw_plate_text, average_confidence, character_details)
        """
        if plate_crop is None or plate_crop.size == 0 or self.reader is None:
            return "", 0.0, []

        candidates = []

        # Pass 1: Run on original RGB/BGR crop
        try:
            res1 = self.reader.readtext(
                plate_crop,
                detail=1,
                paragraph=False
            )
            text1, conf1, details1 = self._clean_and_order_results(res1)
            if text1:
                candidates.append((text1, conf1, details1))
        except Exception as e:
            logger.debug(f"OCR Pass 1 failed: {e}")

        # Pass 2: Run on enhanced grayscale/binary if provided
        if enhanced_gray is not None and enhanced_gray.size > 0:
            try:
                res2 = self.reader.readtext(
                    enhanced_gray,
                    detail=1,
                    paragraph=False
                )
                text2, conf2, details2 = self._clean_and_order_results(res2)
                if text2:
                    candidates.append((text2, conf2, details2))
            except Exception as e:
                logger.debug(f"OCR Pass 2 failed: {e}")

        if not candidates:
            return "", 0.0, []

        # Prefer candidate with length 8-11 or higher confidence
        def candidate_priority(cand):
            txt, conf, _ = cand
            length_bonus = 0.2 if (8 <= len(txt) <= 11) else 0.0
            return conf + length_bonus

        candidates.sort(key=candidate_priority, reverse=True)
        best_text, best_conf, best_details = candidates[0]
        return best_text, best_conf, best_details
