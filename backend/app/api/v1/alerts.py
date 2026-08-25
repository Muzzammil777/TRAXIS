from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.schemas.alert import AlertResponse, AlertUpdate
from backend.app.services.alert_service import alert_service

router = APIRouter(prefix="/alerts", tags=["Alerts"])

@router.get("", response_model=List[AlertResponse])
def get_alerts(
    status: Optional[str] = Query(None, description="Filter by status: NEW, ACKNOWLEDGED, RESOLVED"),
    limit: int = 50,
    db: Session = Depends(get_db)
):
    """Retrieves real-time alert event history."""
    return alert_service.get_alerts(db, limit=limit, status=status)

@router.patch("/{alert_id}", response_model=AlertResponse)
def update_alert(alert_id: str, status_update: AlertUpdate, db: Session = Depends(get_db)):
    """Acknowledge, dismiss, or resolve an alert."""
    alert = alert_service.update_alert_status(db, alert_id, status_update)
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")
    
    # Return formatted response
    alerts_list = alert_service.get_alerts(db, limit=1)
    for a in alerts_list:
        if a.alert_id == alert_id:
            return a
    return AlertResponse(
        alert_id=alert.alert_id,
        alert_type=alert.alert_type,
        plate_number=alert.plate_number,
        camera_id=alert.camera_id,
        timestamp=alert.timestamp,
        confidence=alert.confidence,
        status=alert.status
    )
