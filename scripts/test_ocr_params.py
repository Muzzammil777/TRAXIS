import PIL.Image
# Fix Pillow 10+ backwards compatibility for EasyOCR
if not hasattr(PIL.Image, 'ANTIALIAS'):
    PIL.Image.ANTIALIAS = PIL.Image.LANCZOS

import cv2
import easyocr
import numpy as np

def create_test_plate(plate_str="TN 38 AB 1234", is_yellow=False, is_small=False):
    w, h = (360, 90) if not is_small else (200, 50)
    bg_color = (0, 215, 255) if is_yellow else (255, 255, 255)
    img = np.ones((h, w, 3), dtype=np.uint8)
    img[:] = bg_color
    cv2.rectangle(img, (2, 2), (w-3, h-3), (0, 0, 0), 2)
    scale = 0.9 if not is_small else 0.5
    thick = 2 if not is_small else 1
    cv2.putText(img, plate_str, (15, int(h*0.65)), cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), thick)
    return img

test_cases = [
    ("Standard White Plate", create_test_plate("TN 38 AB 1234", is_yellow=False, is_small=False)),
    ("Commercial Yellow Plate", create_test_plate("TN 47 AB 9999", is_yellow=True, is_small=False)),
    ("Distance / Small Plate", create_test_plate("KA 05 MB 4321", is_yellow=False, is_small=True)),
]

reader = easyocr.Reader(['en'], gpu=False)

print("==================================================")
print("Evaluating Tuned ANPR OCR Detection Engine")
print("==================================================")

for name, img in test_cases:
    print(f"\nTest: {name} (Image: {img.shape[1]}x{img.shape[0]}px)")
    res = reader.readtext(img, detail=1)
    text = " ".join([r[1] for r in res])
    conf = np.mean([r[2] for r in res]) if res else 0.0
    print(f"  [EasyOCR Result] Found: '{text}' (Confidence: {conf:.2%})")

print("\n==================================================")
