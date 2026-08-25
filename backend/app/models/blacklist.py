import uuid
import datetime
from sqlalchemy import Column, String, DateTime, Text
from backend.app.core.database import Base

class Blacklist(Base):
    """Blacklisted vehicle registry."""
    __tablename__ = "blacklist"

    blacklist_id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    plate_number = Column(String(50), unique=True, index=True, nullable=False)
    reason = Column(String(200), nullable=False) # e.g. "Stolen Vehicle", "Traffic Offense", "Wanted"
    severity = Column(String(50), nullable=False, default="HIGH") # LOW, MEDIUM, HIGH, CRITICAL
    status = Column(String(50), nullable=False, default="ACTIVE") # ACTIVE, RESOLVED, ARCHIVED
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    notes = Column(Text, nullable=True)
