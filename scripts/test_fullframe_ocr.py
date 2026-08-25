import cv2
import easyocr
import re
import numpy as np

img = cv2.imread("data/diag_input.jpg")
print(f"Original Frame Size: {img.shape}")

# Resize frame for fast & high accuracy OCR text detection (e.g. max width 1080 or height 720)
h, w = img.shape[:2]
target_w = 960
scale = target_w / float(w)
target_h = int(h * scale)
resized = cv2.resize(img, (target_w, target_h), interpolation=cv2.INTER_AREA)

reader = easyocr.Reader(['en'], gpu=False)
results = reader.readtext(resized, detail=1)

print(f"\nEasyOCR found {len(results)} text detections on full frame:")
for bbox, text, conf in results:
    print(f"  - '{text}' (Conf: {conf:.2f}, Box: {bbox})")
