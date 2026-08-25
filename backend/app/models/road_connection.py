import uuid
from sqlalchemy import Column, String, Float, ForeignKey
from backend.app.core.database import Base

class RoadConnection(Base):
    """Road network graph edge connecting two camera nodes."""
    __tablename__ = "road_connections"

    connection_id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    from_camera = Column(String(50), ForeignKey("cameras.camera_id"), nullable=False, index=True)
    to_camera = Column(String(50), ForeignKey("cameras.camera_id"), nullable=False, index=True)
    road_name = Column(String(200), nullable=False)
    distance_km = Column(Float, nullable=False)
    expected_travel_time_min = Column(Float, nullable=False)
    max_speed_kmh = Column(Float, nullable=False, default=60.0)
