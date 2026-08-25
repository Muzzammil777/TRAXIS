import re
import time
import logging
from collections import defaultdict, Counter
from typing import Optional, Tuple, Dict, Any, List

logger = logging.getLogger("TRAXIS.Validator")

# Indian State & UT 2-Letter Codes
INDIAN_STATE_CODES = {
    "AN", "AP", "AR", "AS", "BR", "CG", "CH", "DD", "DL", "DN", "GA", "GJ",
    "HP", "HR", "JH", "JK", "KA", "KL", "LA", "LD", "MH", "ML", "MN", "MP",
    "MZ", "NL", "OD", "PB", "PY", "RJ", "SK", "TN", "TR", "TS", "UK", "UP", "WB"
}

# Regex patterns for Indian License Plates
INDIAN_PLATE_PATTERNS = [
    # 1. Standard Modern Format: TN38AB1234 or DL01CA9999 or KA05M1234 or TN38A1234
    re.compile(r"^[A-Z]{2}[0-9]{1,2}[A-Z]{1,3}[0-9]{4}$"),
    # 2. Bharat Series (BH): 22BH1234AA or 22BH1234A
    re.compile(r"^[0-9]{2}BH[0-9]{4}[A-Z]{1,2}$"),
    # 3. Commercial / Older 3-digit registration: TN01A123 or TN381234 or TN011234
    re.compile(r"^[A-Z]{2}[0-9]{1,2}[A-Z]{0,3}[0-9]{1,4}$"),
]

# Character Disambiguation Mappings
DIGIT_TO_LETTER = {'0': 'O', '1': 'I', '2': 'Z', '5': 'S', '8': 'B', '7': 'T', '4': 'A', '6': 'G'}
LETTER_TO_DIGIT = {'O': '0', 'I': '1', 'Z': '2', 'S': '5', 'B': '8', 'T': '7', 'D': '0', 'Q': '0', 'A': '4', 'G': '6'}

class PlateValidator:
    """Validates, normalizes, and performs multi-frame consensus or instant debounced validation on Indian OCR observations."""

    def __init__(
        self,
        min_confidence: float = 0.35,
        min_votes: int = 1,
        debounce_sec: float = 4.0,
        track_expiry_sec: float = 5.0
    ):
        self.min_confidence = min_confidence
        self.min_votes = min_votes
        self.debounce_sec = debounce_sec
        self.track_expiry_sec = track_expiry_sec
        
        # Multi-frame consensus tracking: (camera_id, local_track_id) -> list of observations
        self.track_observations = defaultdict(list)
        self.emitted_tracks = set()
        
        # Debounce tracking: (camera_id, normalized_plate) -> last_emitted_timestamp
        self.last_emitted_plates: Dict[Tuple[str, str], float] = {}

    def normalize_plate(self, raw_text: str) -> str:
        """Cleans, extracts, and standardizes raw OCR text with substring searching & positional grammar."""
        if not raw_text:
            return ""
        
        clean = re.sub(r"[^A-Za-z0-9]", "", str(raw_text)).upper()
        if not clean or len(clean) < 6:
            return clean

        # 1. Check for Bharat (BH) Series substring: e.g. 22BH4500AB
        bh_match = re.search(r"([0-9]{2}BH[0-9]{4}[A-Z]{1,2})", clean)
        if bh_match:
            return bh_match.group(1)

        # 2. Check Standard Indian Plates via Sliding Substring Search
        candidates = []
        for i in range(len(clean) - 6):
            cand_state_raw = clean[i:i+2]
            c1 = DIGIT_TO_LETTER.get(cand_state_raw[0], cand_state_raw[0])
            c2 = DIGIT_TO_LETTER.get(cand_state_raw[1], cand_state_raw[1])
            cand_state = c1 + c2

            if cand_state in INDIAN_STATE_CODES:
                rem = clean[i+2:]
                for l in [10, 9, 11, 8]:
                    if len(rem) >= l - 2:
                        sub = cand_state + rem[:l-2]
                        chars = list(sub)
                        last4_start = len(chars) - 4

                        # Disambiguate district code digits
                        for idx in [2, 3]:
                            if idx < last4_start and chars[idx] in LETTER_TO_DIGIT:
                                chars[idx] = LETTER_TO_DIGIT[chars[idx]]

                        # Disambiguate middle series letters
                        for idx in range(4, last4_start):
                            if chars[idx] in DIGIT_TO_LETTER:
                                chars[idx] = DIGIT_TO_LETTER[chars[idx]]

                        # Disambiguate last 4 digits
                        for idx in range(last4_start, len(chars)):
                            if chars[idx] in LETTER_TO_DIGIT:
                                chars[idx] = LETTER_TO_DIGIT[chars[idx]]

                        norm = "".join(chars)

                        # Verify syntax validity
                        if norm[:2].isalpha() and norm[-4:].isdigit():
                            if re.match(r"^[A-Z]{2}[0-9]{1,2}[A-Z]{1,3}[0-9]{4}$", norm) or re.match(r"^[A-Z]{2}[0-9]{1,2}[A-Z]{0,3}[0-9]{1,4}$", norm):
                                candidates.append(norm)

        if candidates:
            # Prioritize standard 10-character formats (e.g. TN38AB1234)
            candidates.sort(key=lambda x: (10 if len(x)==10 else len(x)), reverse=True)
            return candidates[0]

        # 3. Fallback standard length-based normalization if exact state was not substring-matched
        if 8 <= len(clean) <= 11:
            chars = list(clean)
            for idx in [0, 1]:
                if chars[idx] in DIGIT_TO_LETTER:
                    chars[idx] = DIGIT_TO_LETTER[chars[idx]]
            last4_start = len(chars) - 4
            for idx in [2, 3]:
                if idx < last4_start and chars[idx] in LETTER_TO_DIGIT:
                    chars[idx] = LETTER_TO_DIGIT[chars[idx]]
            for idx in range(4, last4_start):
                if chars[idx] in DIGIT_TO_LETTER:
                    chars[idx] = DIGIT_TO_LETTER[chars[idx]]
            for idx in range(last4_start, len(chars)):
                if chars[idx] in LETTER_TO_DIGIT:
                    chars[idx] = LETTER_TO_DIGIT[chars[idx]]
            return "".join(chars)

        return clean

    def is_valid_plate_format(self, plate: str) -> Tuple[bool, str]:
        """Checks whether the normalized string matches Indian registration formats."""
        if not plate or len(plate) < 6 or len(plate) > 12:
            return False, "INVALID_LENGTH"

        for pattern in INDIAN_PLATE_PATTERNS:
            if pattern.match(plate):
                state_code = plate[:2]
                if state_code in INDIAN_STATE_CODES or plate[:2].isdigit():
                    return True, "VALID_STANDARD"
                else:
                    return True, "VALID_CUSTOM_STATE"

        return False, "SYNTAX_MISMATCH"

    def add_observation(
        self,
        camera_id: str,
        local_track_id: int,
        raw_plate: str,
        ocr_confidence: float,
        plate_confidence: float,
        image_path: Optional[str] = None,
        plate_crop_path: Optional[str] = None,
        vehicle_type: str = "CAR"
    ) -> Optional[Dict[str, Any]]:
        """
        Adds an observation to the tracking buffer.
        If min_votes == 1, validates and emits immediately with debounce.
        If min_votes > 1, aggregates observations until min_votes is satisfied.
        """
        track_key = (camera_id, local_track_id)
        if track_key in self.emitted_tracks:
            return None

        normalized = self.normalize_plate(raw_plate)
        is_valid_format, format_status = self.is_valid_plate_format(normalized)

        if not is_valid_format:
            if len(normalized) >= 7 and normalized[:2] in INDIAN_STATE_CODES and normalized[-4:].isdigit():
                is_valid_format = True
                format_status = "VALID_RELAXED"

        if not is_valid_format or ocr_confidence < self.min_confidence:
            return None

        # Mode A: Instant Validation (min_votes <= 1)
        if self.min_votes <= 1:
            now = time.time()
            debounce_key = (camera_id, normalized)
            last_time = self.last_emitted_plates.get(debounce_key, 0.0)

            if now - last_time < self.debounce_sec:
                return None

            self.last_emitted_plates[debounce_key] = now
            self.emitted_tracks.add(track_key)

            validated_event = {
                "camera_id": camera_id,
                "local_track_id": local_track_id,
                "plate_number": normalized,
                "ocr_confidence": round(float(ocr_confidence), 3),
                "vehicle_type": vehicle_type,
                "plate_crop_path": plate_crop_path,
                "image_path": image_path,
                "votes_count": 1,
                "format_status": format_status
            }
            logger.info(f"[{camera_id}] 🎯 VALIDATED PLATE: {normalized} (Confidence: {ocr_confidence:.1%}, Type: {vehicle_type})")
            return validated_event

        # Mode B: Multi-Frame Consensus Voting (min_votes > 1)
        obs = {
            "timestamp": time.time(),
            "raw_plate": raw_plate,
            "normalized_plate": normalized,
            "ocr_confidence": ocr_confidence,
            "plate_confidence": plate_confidence,
            "is_valid_format": is_valid_format,
            "format_status": format_status,
            "image_path": image_path,
            "plate_crop_path": plate_crop_path,
            "vehicle_type": vehicle_type
        }
        self.track_observations[track_key].append(obs)

        # Purge expired observations
        now = time.time()
        self.track_observations[track_key] = [
            o for o in self.track_observations[track_key] if now - o["timestamp"] <= self.track_expiry_sec
        ]

        obs_list = self.track_observations[track_key]
        valid_obs = [o for o in obs_list if o["is_valid_format"] and o["ocr_confidence"] >= self.min_confidence]

        if len(valid_obs) >= self.min_votes or (len(valid_obs) >= 2 and any(o["ocr_confidence"] >= 0.85 for o in valid_obs)):
            plate_votes = Counter()
            plate_conf_sums = defaultdict(float)
            plate_crops = {}
            full_images = {}
            veh_types = Counter()

            for o in valid_obs:
                plt = o["normalized_plate"]
                plate_votes[plt] += 1
                plate_conf_sums[plt] += o["ocr_confidence"]
                veh_types[o["vehicle_type"]] += 1
                if o["plate_crop_path"]:
                    plate_crops[plt] = o["plate_crop_path"]
                if o["image_path"]:
                    full_images[plt] = o["image_path"]

            best_plate = max(plate_votes.keys(), key=lambda p: plate_votes[p] * (plate_conf_sums[p] / plate_votes[p]))
            avg_conf = round(plate_conf_sums[best_plate] / plate_votes[best_plate], 3)
            best_veh_type = veh_types.most_common(1)[0][0]

            self.emitted_tracks.add(track_key)

            validated_event = {
                "camera_id": camera_id,
                "local_track_id": local_track_id,
                "plate_number": best_plate,
                "ocr_confidence": avg_conf,
                "vehicle_type": best_veh_type,
                "plate_crop_path": plate_crops.get(best_plate),
                "image_path": full_images.get(best_plate),
                "votes_count": plate_votes[best_plate],
                "format_status": "VALID_CONSENSUS"
            }
            logger.info(f"[{camera_id}] 🎯 VALIDATED CONSENSUS PLATE: {best_plate} (Conf: {avg_conf}, Votes: {plate_votes[best_plate]})")
            return validated_event

        return None
