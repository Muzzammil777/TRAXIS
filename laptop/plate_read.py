"""Rank actual plate observations without changing the model's text."""

from dataclasses import dataclass
import math
from statistics import mean


OCR_REVIEW_THRESHOLD = .80
MIN_PLATE_HEIGHT = 12
# Same pairs as the optional lookalike search. Used only to flag uncertainty.
LOOKALIKE_PAIRS = ("O0", "I1", "B8", "S5")
LOOKALIKES = str.maketrans({letter: digit for letter, digit in LOOKALIKE_PAIRS})
AMBIGUOUS_CHARS = frozenset("".join(LOOKALIKE_PAIRS))


def read_status(key, reliable, confident_reads):
    if not key:
        return "unreadable"
    if reliable and confident_reads == {key}:
        return "readable"
    return "uncertain"


@dataclass
class Candidate:
    timestamp_ms: int
    vehicle_confidence: float
    plate_confidence: float | None = None
    ocr_confidence: float | None = None
    raw_ocr: str | None = None
    normalized: str = ""
    vehicle: bytes = b""
    plate: bytes | None = None
    vehicle_category: str | None = None
    reliable: bool = False
    plate_area: int = 0

    def record_ocr(self, result, shape):
        height, width = shape[:2]
        self.plate_area = height * width
        if result is None or not result.text:
            return
        self.raw_ocr = result.text
        # Only the separators accepted by the API may be removed. An internal
        # model padding symbol means that a character is missing.
        key = result.text.replace(" ", "").replace("-", "")
        if key.isascii() and key.isalnum():
            self.normalized = key.upper()
        confidence = result.confidence
        if isinstance(confidence, list):
            # CCT removes trailing padding from the string but still returns
            # probabilities for every output slot, including the empty ones.
            if len(confidence) < len(result.text):
                return
            scores = [score for char, score in zip(result.text, confidence) if char not in " -"]
        else:
            scores = [confidence]
        if not scores or any(score is None or not math.isfinite(score) or not 0 <= score <= 1 for score in scores):
            return
        self.ocr_confidence = float(mean(scores))
        # A high average can conceal a weak character or an undersampled plate.
        self.reliable = self.confident_text and height >= MIN_PLATE_HEIGHT and min(scores) >= .5

    @property
    def confident_text(self):
        # Even an undersampled crop can contradict another frame.
        return len(self.normalized) >= 4 and (self.ocr_confidence or 0) >= OCR_REVIEW_THRESHOLD

    @property
    def needs_lookalike_check(self):
        return self.reliable and not AMBIGUOUS_CHARS.isdisjoint(self.normalized)

    def rank(self):
        return (self.reliable, len(self.normalized) >= 4, bool(self.normalized),
                self.plate_confidence is not None, self.ocr_confidence or 0,
                self.plate_confidence or 0, self.plate_area, self.vehicle_confidence)

    def conflicts_with(self, other):
        return (self.reliable and other.reliable and self.normalized != other.normalized
                and self.normalized.translate(LOOKALIKES) == other.normalized.translate(LOOKALIKES))


def overlaps_another_vehicle(plate, track_id, vehicles):
    """Check the centre of a vehicle-local plate box in full-frame coordinates."""
    if len(vehicles) < 2:
        return False
    left, top, _, _ = vehicles[track_id]
    x = max(0, math.floor(left)) + (plate.x1 + plate.x2) / 2
    y = max(0, math.floor(top)) + (plate.y1 + plate.y2) / 2
    return any(other != track_id and x1 <= x < x2 and y1 <= y < y2
               for other, (x1, y1, x2, y2) in vehicles.items())
