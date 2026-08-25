import os
from pathlib import Path
from pydantic_settings import BaseSettings

BASE_DIR = Path(__file__).resolve().parent.parent.parent.parent
DATA_DIR = BASE_DIR / "data"
CROPS_DIR = DATA_DIR / "crops"
MODELS_DIR = BASE_DIR / "models"
SAMPLE_VIDEOS_DIR = DATA_DIR / "sample_videos"

# Ensure essential directories exist
DATA_DIR.mkdir(exist_ok=True, parents=True)
CROPS_DIR.mkdir(exist_ok=True, parents=True)
MODELS_DIR.mkdir(exist_ok=True, parents=True)
SAMPLE_VIDEOS_DIR.mkdir(exist_ok=True, parents=True)

class Settings(BaseSettings):
    PROJECT_NAME: str = "TRAXIS"
    PROJECT_TITLE: str = "City-Wide AI Engine for Multi-Camera ANPR Trajectory Tracking and Urban Traffic Analytics"
    API_V1_STR: str = "/api/v1"
    
    # Database
    DATABASE_URL: str = f"sqlite:///{DATA_DIR / 'traxis.db'}"
    
    # Storage Paths
    BASE_DIR: Path = BASE_DIR
    DATA_DIR: Path = DATA_DIR
    CROPS_DIR: Path = CROPS_DIR
    MODELS_DIR: Path = MODELS_DIR
    SAMPLE_VIDEOS_DIR: Path = SAMPLE_VIDEOS_DIR
    
    # AI Pipeline Models
    YOLO_VEHICLE_MODEL: str = "yolov8n.pt"
    YOLO_PLATE_MODEL: str = str(MODELS_DIR / "plate_detector.pt")
    
    # OCR & Validation Thresholds
    MIN_OCR_CONFIDENCE: float = 0.60
    MIN_PLATE_DET_CONFIDENCE: float = 0.40
    TEMPORAL_VOTING_WINDOW: int = 5  # Frames to vote across for a vehicle track
    TRACK_EXPIRY_SECONDS: float = 4.0
    
    # Speed & Anomaly Thresholds
    SPEED_LIMIT_DEFAULT_KMH: float = 60.0
    SPEED_ANOMALY_THRESHOLD_KMH: float = 120.0
    IMPOSSIBLE_SPEED_KMH: float = 180.0
    TRIP_SESSION_TIMEOUT_MINUTES: float = 180.0 # 3 hours between trips
    
    # Camera Defaults (Karur Road Network)
    DEFAULT_CAMERAS: list = [
        {
            "camera_id": "CAM_A",
            "camera_name": "Gandhigramam",
            "location_name": "Gandhigramam Junction, Karur",
            "latitude": 10.9575,
            "longitude": 78.0768,
            "stream_url": "STANDBY",
            "stream_type": "SMARTPHONE_IP",
            "status": "ACTIVE"
        },
        {
            "camera_id": "CAM_B",
            "camera_name": "Sungagate",
            "location_name": "Sungagate Checkpoint, Karur",
            "latitude": 10.9632,
            "longitude": 78.0815,
            "stream_url": "STANDBY",
            "stream_type": "SMARTPHONE_IP",
            "status": "ACTIVE"
        },
        {
            "camera_id": "CAM_C",
            "camera_name": "Thanthonimalai Arch",
            "location_name": "Thanthonimalai Arch, Karur",
            "latitude": 10.9380,
            "longitude": 78.0850,
            "stream_url": "STANDBY",
            "stream_type": "SMARTPHONE_IP",
            "status": "ACTIVE"
        },
        {
            "camera_id": "CAM_D",
            "camera_name": "Karur Center",
            "location_name": "Karur Central Bus Stand / Main Road",
            "latitude": 10.9601,
            "longitude": 78.0874,
            "stream_url": "STANDBY",
            "stream_type": "SMARTPHONE_IP",
            "status": "ACTIVE"
        }
    ]

    class Config:
        case_sensitive = True

settings = Settings()
