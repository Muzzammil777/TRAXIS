import pytest
from backend.app.core.database import SessionLocal
from backend.app.services.alert_service import alert_service
from backend.app.schemas.alert import BlacklistCreate, BlacklistUpdate

def test_blacklist_crud_and_alerts():
    db = SessionLocal()
    try:
        # Create
        item = BlacklistCreate(
            plate_number="TEST_BL_9999",
            reason="Test Stolen Vehicle Alert",
            severity="CRITICAL",
            status="ACTIVE"
        )
        created = alert_service.add_to_blacklist(db, item)
        assert created.plate_number == "TEST_BL_9999"
        assert created.severity == "CRITICAL"

        # Update
        update_data = BlacklistUpdate(status="RESOLVED", reason="Recovered Vehicle")
        updated = alert_service.update_blacklist(db, created.blacklist_id, update_data)
        assert updated.status == "RESOLVED"
        assert updated.reason == "Recovered Vehicle"

        # Delete
        success = alert_service.delete_blacklist(db, created.blacklist_id)
        assert success is True
    finally:
        db.close()
