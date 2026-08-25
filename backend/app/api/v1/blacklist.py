from typing import List
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.schemas.alert import BlacklistCreate, BlacklistUpdate, BlacklistResponse
from backend.app.services.alert_service import alert_service

router = APIRouter(prefix="/blacklist", tags=["Blacklist"])

@router.get("", response_model=List[BlacklistResponse])
def get_blacklist(db: Session = Depends(get_db)):
    """Retrieves all flagged vehicles on the Blacklist."""
    return alert_service.get_blacklist(db)

@router.post("", response_model=BlacklistResponse)
def add_to_blacklist(item: BlacklistCreate, db: Session = Depends(get_db)):
    """Flags a license plate for automatic real-time detection alerts."""
    return alert_service.add_to_blacklist(db, item)

@router.put("/{blacklist_id}", response_model=BlacklistResponse)
def update_blacklist_entry(blacklist_id: str, item: BlacklistUpdate, db: Session = Depends(get_db)):
    """Updates reason, severity, or active status of a blacklisted vehicle."""
    updated = alert_service.update_blacklist(db, blacklist_id, item)
    if not updated:
        raise HTTPException(status_code=404, detail="Blacklist entry not found")
    return updated

@router.delete("/{blacklist_id}")
def delete_blacklist_entry(blacklist_id: str, db: Session = Depends(get_db)):
    """Removes a vehicle from the active blacklist."""
    success = alert_service.delete_blacklist(db, blacklist_id)
    if not success:
        raise HTTPException(status_code=404, detail="Blacklist entry not found")
    return {"status": "success", "message": "Vehicle removed from blacklist"}
