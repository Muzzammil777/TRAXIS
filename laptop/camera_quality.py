"""Low-cost scene diagnostics and normalized crossing checks."""

import cv2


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
