"""Low-cost scene diagnostics and normalized crossing checks."""

import cv2


def detection_window(region, width, height):
    """Zoom at most 2×, keeping context above the bottom-centre tracking anchors."""
    xs, ys = zip(*region)
    left, right = min(xs), max(xs)
    top, bottom = min(ys), max(ys)
    # Preserve the frame aspect ratio so YOLO's single pass has the usual input budget.
    span = min(1.0, max(.5, 1.5 * (right - left), 1.75 * (bottom - top)))
    w, h = max(1, round(span * width)), max(1, round(span * height))
    x = round((left + right) * width / 2 - w / 2)
    # Put three quarters of the vertical margin above the region.
    y = round(top * height - .75 * (span - (bottom - top)) * height)
    x, y = min(width - w, max(0, x)), min(height - h, max(0, y))
    return x, y, x + w, y + h


def frame_quality(gray, unchanged_seconds):
    return {
        "mean_brightness": round(float(gray.mean()), 2),
        "sharpness": round(min(100_000, float(cv2.Laplacian(gray, cv2.CV_64F).var())), 2),
        "highlight_fraction": round(float((gray >= 245).mean()), 4),
        "low_light_fraction": round(float((gray <= 35).mean()), 4),
        "unchanged_seconds": round(min(864_000, unchanged_seconds), 2),
    }


def crossing_direction(start, end, before, after):
    def side(a, b, point):
        return (b[0] - a[0]) * (point[1] - a[1]) - (b[1] - a[1]) * (point[0] - a[0])

    initial, final = side(start, end, before), side(start, end, after)
    if initial * final >= 0 or side(before, after, start) * side(before, after, end) >= 0:
        return 0
    return 1 if final > 0 else -1
