from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.schemas.analytics import MacroAnalyticsResponse
from backend.app.services.analytics_service import analytics_service

router = APIRouter(prefix="/analytics", tags=["Analytics"])

@router.get("/macro", response_model=MacroAnalyticsResponse)
def get_macro_traffic_analytics(db: Session = Depends(get_db)):
    """
    Returns city-wide aggregated traffic intelligence:
    - Hourly volume trends
    - Camera traffic load
    - Route usage counts & average speeds
    - Origin-Destination (OD) Matrix
    - Corridor Congestion Ratios (Travel Time Ratio)
    - Fleet vehicle composition
    - Spatial density heatmap coordinates
    """
    return analytics_service.get_macro_analytics(db)
