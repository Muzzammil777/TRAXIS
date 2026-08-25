import cv2
import numpy as np

def create_realistic_plate_scene():
    # 720p frame
    frame = np.ones((720, 1280, 3), dtype=np.uint8) * 180
    # Car body
    cv2.rectangle(frame, (200, 150), (1080, 620), (50, 50, 60), -1)
    # Bumper
    cv2.rectangle(frame, (350, 420), (930, 580), (30, 30, 35), -1)
    # White Number plate (HSRP style: 360x90)
    cv2.rectangle(frame, (460, 450), (820, 540), (255, 255, 255), -1)
    cv2.rectangle(frame, (460, 450), (820, 540), (0, 0, 0), 3)
    cv2.putText(frame, "IND", (470, 495), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (220, 80, 0), 1)
    cv2.putText(frame, "TN 38 AB 1234", (510, 508), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (0, 0, 0), 3)
    return frame

img = create_realistic_plate_scene()
print(f"Original Scene Size: {img.shape}")

# Old preprocessor logic:
h, w = img.shape[:2]
aspect = w / float(h)
old_resized = cv2.resize(img, (int(80 * aspect), 80))
print(f"Old Preprocessor Shrinks Frame to: {old_resized.shape} (Plate characters become ~3 pixels high!)")

# Better preprocessor logic:
# 1. If tight plate crop (h <= 200), upscale so height is 140px for crisp OCR.
# 2. If larger vehicle crop / full frame, keep high resolution (e.g. width 960 to 1280).
if h <= 200:
    scale = 140.0 / max(1, h)
    new_h, new_w = 140, int(w * scale)
    new_resized = cv2.resize(img, (new_w, new_h), interpolation=cv2.INTER_CUBIC)
else:
    # Cap max dimension to 960 for fast inference while preserving high detail
    scale = min(1.0, 960.0 / max(w, h))
    new_resized = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)

print(f"New Preprocessor Resizes to: {new_resized.shape} (Plate characters remain crisp and legible!)")
