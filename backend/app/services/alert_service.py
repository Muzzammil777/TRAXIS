import logging
from typing import List, Optional, Dict, Any
from sqlalchemy.orm import Session
from sqlalchemy import desc

from backend.app.models.blacklist import Blacklist
from backend.app.models.alert import Alert
from backend.app.models.camera import Camera
from backend.app.models.detection import Detection
from backend.app.schemas.alert import (
    BlacklistCreate, BlacklistUpdate, BlacklistResponse,
    AlertResponse, AlertUpdate
)

logger = logging.getLogger("TRAXIS.AlertService")

class AlertService:
    """Manages Blacklist vehicle database and real-time alert life cycles."""

    def get_blacklist(self, db: Session) -> List[Blacklist]:
        return db.query(Blacklist).order_by(desc(Blacklist.created_at)).all()

    def add_to_blacklist(self, db: Session, item: BlacklistCreate) -> Blacklist:
        clean_plate = item.plate_number.replace(" ", "").upper()
        existing = db.query(Blacklist).filter(Blacklist.plate_number == clean_plate).first()
        if existing:
            existing.reason = item.reason
            existing.severity = item.severity
            existing.status = item.status
            existing.notes = item.notes
            db.commit()
            db.refresh(existing)
            return existing

        new_entry = Blacklist(
            plate_number=clean_plate,
            reason=item.reason,
            severity=item.severity,
            status=item.status,
            notes=item.notes
        )
        db.add(new_entry)
        db.commit()
        db.refresh(new_entry)
        logger.info(f"Added plate {clean_plate} to Blacklist (Reason: {item.reason})")
        return new_entry

    def update_blacklist(self, db: Session, blacklist_id: str, update_data: BlacklistUpdate) -> Optional[Blacklist]:
        entry = db.query(Blacklist).filter(Blacklist.blacklist_id == blacklist_id).first()
        if not entry:
            return None
        if update_data.reason is not None:
            entry.reason = update_data.reason
        if update_data.severity is not None:
            entry.severity = update_data.severity
        if update_data.status is not None:
            entry.status = update_data.status
        if update_data.notes is not None:
            entry.notes = update_data.notes
        db.commit()
        db.refresh(entry)
        return entry

    def delete_blacklist(self, db: Session, blacklist_id: str) -> bool:
        entry = db.query(Blacklist).filter(Blacklist.blacklist_id == blacklist_id).first()
        if not entry:
            return False
        db.delete(entry)
        db.commit()
        return True

    def get_alerts(self, db: Session, limit: int = 50, status: Optional[str] = None) -> List[AlertResponse]:
        query = db.query(Alert)
        if status:
            query = query.filter(Alert.status == status)
        alerts = query.order_by(desc(Alert.timestamp)).limit(limit).all()

        cameras = {c.camera_id: c for c in db.query(Camera).all()}
        
        results = []
        for a in alerts:
            cam = cameras.get(a.camera_id)
            det = db.query(Detection).filter(Detection.detection_id == a.detection_id).first() if a.detection_id else None
            
            results.append(AlertResponse(
                alert_id=a.alert_id,
                alert_type=a.alert_type,
                plate_number=a.plate_number,
                camera_id=a.camera_id,
                detection_id=a.detection_id,
                timestamp=a.timestamp,
                confidence=a.confidence,
                details=a.details,
                status=a.status,
                camera_name=cam.camera_name if cam else a.camera_id,
                location_name=cam.location_name if cam else "",
                image_path=det.image_path if det else None,
                plate_crop_path=det.plate_crop_path if det else None
            ))
        return results

    def update_alert_status(self, db: Session, alert_id: str, status_update: AlertUpdate) -> Optional[Alert]:
        alert = db.query(Alert).filter(Alert.alert_id == alert_id).first()
        if not alert:
            return None
        alert.status = status_update.status
        db.commit()
        db.refresh(alert)
        return alert

alert_service = AlertService()
