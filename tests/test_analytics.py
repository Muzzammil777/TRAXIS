import pytest
from backend.app.core.database import SessionLocal
from backend.app.services.analytics_service import analytics_service

def test_macro_traffic_analytics():
    db = SessionLocal()
    try:
        res = analytics_service.get_macro_analytics(db)
        assert res is not None
        assert res.total_detections_today >= 0
        assert len(res.hourly_trends) == 24
        assert len(res.camera_volumes) == 4
        assert len(res.congestion_indicators) > 0
        assert len(res.heatmap_data) == 4
        
        # Verify heatmap intensity ranges 0.0 to 1.0
        for pt in res.heatmap_data:
            assert 0.0 <= pt.intensity <= 1.0
    finally:
        db.close()
