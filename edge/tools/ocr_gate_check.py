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
covered = 0
scores = {"vehicle": [], "full": []}
small_vehicle = 0
associated = full_eligible = 0
input_widths = []


def inspect_crop(im, box, target, mode):
    """Measure the peak before thresholding, even when no detection passes."""
    lo = np.floor(box[:2])
    scale = np.ceil(box[2:]) - lo
    if mode == "vehicle":
        input_widths.append(300 * (target[2] - target[0]) / scale[0])
    score, normalized = plates(crop(im, box))
    assert np.isfinite(score) and np.isfinite(normalized).all()
    mapped = np.tile(lo, 2) + np.tile(scale, 2) * normalized.clip(0, 1)
    overlap = np.maximum(
        0, np.minimum(mapped[2:], target[2:]) - np.maximum(mapped[:2], target[:2])
    ).prod()
    union = (
        np.prod(mapped[2:] - mapped[:2]) + np.prod(target[2:] - target[:2]) - overlap
    )
    scores[mode].append((score, overlap / union))
    return score, mapped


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
            target = np.array([x, y, x + width, y + h])
            lo, hi = np.floor(box[:2]), np.ceil(box[2:])
            if np.any(hi - lo < 32):
                small_vehicle += 1
                continue
            if np.all(lo <= target[:2]) and np.all(hi >= target[2:]):
                covered += 1
            # Same frames and detector, changing only the region fed to SSD.
            full_score, full_box = inspect_crop(
                im, np.array([0, 0, 416, 416]), target, "full"
            )
            # Count only candidates wholly inside the selected vehicle for this comparison.
            if (
                full_score > 0.5
                and np.all(full_box[:2] >= lo)
                and np.all(full_box[2:] <= hi)
            ):
                associated += 1
                fw, fh = np.ceil(full_box[2:]) - np.floor(full_box[:2])
                if fw >= 32 and fh >= 8 and fw >= fh:
                    full_eligible += 1
            z, b = inspect_crop(im, box, target, "vehicle")
            if z <= 0.5:
                continue
            detected += 1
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

print("vehicle boxes too small, fully containing target:", small_vehicle, covered)
if input_widths:
    print(
        "target width in 300px SSD vehicle input (min, median, max):",
        np.percentile(input_widths, [0, 50, 100]).round(2),
    )
for mode, results in scores.items():
    if not results:
        continue
    peaks, ious = np.array(results).T
    print(
        mode,
        "SSD score (median, max):",
        np.percentile(peaks, [50, 100]).round(6),
        "peak IoU >= 0.5:",
        sum(ious >= 0.5),
        "score > 0.5:",
        sum(peaks > 0.5),
        "both:",
        sum((ious >= 0.5) & (peaks > 0.5)),
    )

print("full comparison only, inside vehicle, OCR eligible:", associated, full_eligible)
