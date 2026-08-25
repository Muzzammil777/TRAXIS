from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.schemas.trajectory import TrajectoryResponse
from backend.app.services.trajectory_service import trajectory_service

router = APIRouter(prefix="/trajectory", tags=["Trajectory"])

@router.get("/{plate_number}", response_model=TrajectoryResponse)
def get_vehicle_trajectory(plate_number: str, db: Session = Depends(get_db)):
    """
    Reconstructs the multi-camera chronological trajectory for a license plate,
    resolving road graph topology, calculating estimated speeds, and distinguishing
    OBSERVED vs INFERRED camera nodes.
    """
    clean_plate = plate_number.replace(" ", "").upper()
    traj = trajectory_service.get_vehicle_trajectory(db, clean_plate)
    if not traj:
        raise HTTPException(status_code=404, detail=f"No trajectory history found for plate: {clean_plate}")
    return traj
