"""Optional synthetic scale check. Run from repo root, without arguments.
Count scenes reaching each gate. This is a diagnostic, not a benchmark.
"""

from pathlib import Path
import numpy as np
from plate_reference import scene, rgb, vehicle, crop, plates

glyphs = np.frombuffer(
    Path("edge/app/src/main/assets/test42-gray.bin").read_bytes(), np.uint8
).reshape(64, 200)
total = vehicles = detected = eligible = 0
for k in [1.2, 1.3, 1.4, 1.1, 1, 1.5]:
    for width in [34, 32, 36, 40]:
        for blue in [False, True]:
            total += 1
            ids = ((np.arange(416) - 208) * k + 208).astype(int).clip(0, 415)
            raw = scene(0.15, 80)[:, ids[:, None], ids]
            h = round(width * 0.32)
            x = 208 - width // 2
            y = 208 + round(71 / k) - h // 2
            patch = (
                glyphs[
                    (np.arange(h) * 64 // h)[:, None], np.arange(width) * 200 // width
                ]
                / 255
            )
            raw[:, y : y + h, x : x + width] = (
                np.stack([220 - 155 * patch, 128 + 68 * patch, 128 - 27 * patch])
                if blue
                else np.stack([20 + 205 * patch, 128 + patch * 0, 128 + patch * 0])
            )
            im = rgb(raw)
            c, p, box = vehicle(im)
            if c not in [2, 3, 5, 7] or p <= 0.35:
                continue
            vehicles += 1
            z, b = plates(crop(im, box))
            if z <= 0.5:
                continue
            detected += 1
            lo = np.floor(box[:2])
            scale = np.ceil(box[2:]) - lo
            b = np.tile(lo, 2) + np.tile(scale, 2) * b.clip(0, 1)
            w, h = np.ceil(b[2:]) - np.floor(b[:2])
            if w >= 32 and h >= 8 and w >= h:
                eligible += 1
print(
    "scenes, top vehicles, plate candidates, OCR eligible:",
    total,
    vehicles,
    detected,
    eligible,
)
