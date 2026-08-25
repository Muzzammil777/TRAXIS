import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import PIL.Image
if not hasattr(PIL.Image, 'ANTIALIAS'):
    PIL.Image.ANTIALIAS = PIL.Image.LANCZOS

import cv2
import easyocr
import numpy as np
import re

from scripts.test_preprocessor_res import create_realistic_plate_scene

frame = create_realistic_plate_scene()

# Initialize reader
reader = easyocr.Reader(['en'], gpu=False)

# Run OCR directly on the 960px resized frame
h, w = frame.shape[:2]
scale = min(1.0, 960.0 / max(w, h))
inf_frame = cv2.resize(frame, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)

results = reader.readtext(inf_frame, detail=1)
print(f"EasyOCR Results on Full Scene ({inf_frame.shape[1]}x{inf_frame.shape[0]}):")
extracted = []
for bbox, text, conf in results:
    print(f"  - Box: {bbox} | Text: '{text}' (Confidence: {conf:.2%})")
    clean = re.sub(r"[^A-Za-z0-9]", "", text).upper()
    if clean:
        extracted.append(clean)

full_str = "".join(extracted)
print(f"\nCombined OCR: '{full_str}'")

# Normalize
from backend.app.ai_pipeline.validator import PlateValidator
validator = PlateValidator()
normalized = validator.normalize_plate(full_str)
is_valid, status = validator.is_valid_plate_format(normalized)
print(f"Normalized: '{normalized}' | Valid: {is_valid} ({status})")
