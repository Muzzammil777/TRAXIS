import pytest
from backend.app.ai_pipeline.validator import PlateValidator

def test_indian_plate_normalization():
    validator = PlateValidator()
    
    # Test whitespace and punctuation removal
    assert validator.normalize_plate("tn-38-ab-1234") == "TN38AB1234"
    assert validator.normalize_plate("KA 05 MB 9999") == "KA05MB9999"
    assert validator.normalize_plate("  dl.01.ca.0001 ") == "DL01CA0001"

def test_indian_plate_syntax_disambiguation():
    validator = PlateValidator()
    
    # Digit in state code position (0 -> O, 1 -> I, 8 -> B, 7 -> T)
    # e.g. "7N38AB1234" -> "TN38AB1234"
    assert validator.normalize_plate("7N38AB1234") == "TN38AB1234"
    
    # Letter in district code position (O -> 0, I -> 1, B -> 8)
    # e.g. "TN3OAB1234" -> "TN30AB1234"
    assert validator.normalize_plate("TN3OAB1234") == "TN30AB1234"
    assert validator.normalize_plate("TNI2AB1234") == "TN12AB1234"
    
    # Middle Series Letter (8 -> B in position 4/5)
    assert validator.normalize_plate("TN38A81234") == "TN38AB1234"

    # Letter in last 4 digits (O -> 0, I -> 1, B -> 8, Z -> 2)
    # e.g. "TN38AB12O4" -> "TN38AB1204"
    assert validator.normalize_plate("TN38AB12O4") == "TN38AB1204"
    assert validator.normalize_plate("TN38AB123B") == "TN38AB1238"

    # Bharat (BH) Series
    assert validator.normalize_plate("22BH4500AB") == "22BH4500AB"

def test_indian_plate_format_validation():
    validator = PlateValidator()
    
    # Valid standard plates
    is_valid, status = validator.is_valid_plate_format("TN38AB1234")
    assert is_valid is True
    assert "VALID" in status

    # Valid Bharat (BH) series
    is_valid_bh, status_bh = validator.is_valid_plate_format("22BH1234AA")
    assert is_valid_bh is True

    # Invalid length / syntax
    is_valid_bad, status_bad = validator.is_valid_plate_format("XYZ")
    assert is_valid_bad is False
    assert status_bad == "INVALID_LENGTH"

def test_temporal_consensus_voting():
    validator = PlateValidator(min_votes=3, min_confidence=0.60)
    
    cam_id = "CAM_A"
    track_id = 101

    # Frame 1: Low confidence noisy observation
    res1 = validator.add_observation(cam_id, track_id, "TN38A81234", 0.62, 0.85)
    assert res1 is None # Not enough consensus yet

    # Frame 2: Moderate confidence
    res2 = validator.add_observation(cam_id, track_id, "TN38AB1234", 0.70, 0.88)
    assert res2 is None # Still requires 3rd vote or high conf

    # Frame 3: Valid observation -> triggers 3-vote consensus
    res3 = validator.add_observation(cam_id, track_id, "TN38AB1234", 0.75, 0.90)
    assert res3 is not None
    assert res3["plate_number"] == "TN38AB1234"
    assert res3["camera_id"] == "CAM_A"
    assert res3["local_track_id"] == 101

    # Subsequent frame for same track should not duplicate emit
    res4 = validator.add_observation(cam_id, track_id, "TN38AB1234", 0.96, 0.93)
    assert res4 is None
