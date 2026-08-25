import cv2
import numpy as np
from typing import Tuple, Optional

class PlatePreprocessor:
    """Preprocesses cropped license plate images or full frames to maximize OCR character recognition accuracy."""

    def __init__(self, target_plate_height: int = 140):
        self.target_plate_height = target_plate_height
        self.clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))

    def resize_for_ocr(self, img: np.ndarray) -> np.ndarray:
        """Intelligently scales image to optimal resolution for OCR neural network."""
        h, w = img.shape[:2]
        if h == 0 or w == 0:
            return img

        # Case A: Tight Plate Crop (e.g. height <= 200px) -> Scale height to 140px for crisp characters
        if h <= 200:
            scale = self.target_plate_height / float(max(1, h))
            new_w = int(w * scale)
            return cv2.resize(img, (new_w, self.target_plate_height), interpolation=cv2.INTER_CUBIC)

        # Case B: Large Vehicle Crop or Full Scene -> Cap max width to 960px while preserving high detail
        if w > 960 or h > 720:
            scale = min(960.0 / float(w), 720.0 / float(h))
            new_w = int(w * scale)
            new_h = int(h * scale)
            return cv2.resize(img, (new_w, new_h), interpolation=cv2.INTER_AREA)

        return img

    def deskew_plate(self, img_gray: np.ndarray) -> np.ndarray:
        """Detects skew angle and rotates the image to horizontal alignment."""
        try:
            thresh = cv2.threshold(img_gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1]
            coords = np.column_stack(np.where(thresh > 0))
            if len(coords) < 50:
                return img_gray

            angle = cv2.minAreaRect(coords)[-1]
            if angle < -45:
                angle = -(90 + angle)
            elif angle > 45:
                angle = 90 - angle

            if abs(angle) > 1.0 and abs(angle) < 25.0:
                h, w = img_gray.shape[:2]
                center = (w // 2, h // 2)
                M = cv2.getRotationMatrix2D(center, angle, 1.0)
                rotated = cv2.warpAffine(img_gray, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
                return rotated
        except Exception:
            pass
        return img_gray

    def preprocess(self, plate_img: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        """
        Runs resolution-preserving preprocessing pipeline.
        Returns: (enhanced_gray, binary_thresh)
        """
        if plate_img is None or plate_img.size == 0:
            return np.zeros((140, 360), dtype=np.uint8), np.zeros((140, 360), dtype=np.uint8)

        # 1. Standardize Resolution without crushing details
        resized = self.resize_for_ocr(plate_img)

        # 2. Convert to Grayscale
        if len(resized.shape) == 3:
            gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY)
        else:
            gray = resized.copy()

        # 3. Deskew
        deskewed = self.deskew_plate(gray)

        # 4. Bilateral Filtering for edge-preserving denoising
        denoised = cv2.bilateralFilter(deskewed, d=7, sigmaColor=50, sigmaSpace=50)

        # 5. CLAHE (Adaptive Contrast Enhancement)
        enhanced = self.clahe.apply(denoised)

        # 6. Adaptive Thresholding
        binary = cv2.adaptiveThreshold(
            enhanced, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 15, 3
        )

        return enhanced, binary
