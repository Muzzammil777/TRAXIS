import re
from string import ascii_lowercase, ascii_uppercase


PLATE_TRANSLATION = str.maketrans(ascii_lowercase, ascii_uppercase, " -")


def plate_key(value: str | None):
    key = (value or "").translate(PLATE_TRANSLATION)
    return key if re.fullmatch("[A-Z0-9]+", key) else None


def sighting_data(row):
    return {
        "id": row.id, "camera": row.camera, "clip_sha256": row.clip_sha256,
        "passage_start_ms": row.passage_start_ms, "timestamp_ms": row.timestamp_ms,
        "raw_ocr": row.raw_ocr, "normalized_plate": row.plate_key,
        "read_status": row.read_status, "vehicle_category": row.vehicle_category, "vehicle_confidence": row.vehicle_confidence,
        "plate_confidence": row.plate_confidence, "ocr_confidence": row.ocr_confidence,
        "has_plate_crop": row.plate_path is not None, "frame_count": row.frame_count,
        "camera_id": row.camera_id, "location": row.location_name,
        "captured_at": row.captured_at.isoformat() if row.captured_at else None,
        "observed_at": row.observed_at.isoformat() if row.observed_at else None,
        "latitude": row.latitude, "longitude": row.longitude,
    }
