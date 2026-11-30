from fastapi import APIRouter, Depends, HTTPException, Path, status
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, get_db
from app.models import User
from app.schemas.vehicle import VehicleResponse
from app.services.assignment_service import (
    VehicleAccessDeniedError,
    VehicleNotFoundError,
    get_user_vehicle_by_id,
)

router = APIRouter(prefix="/vehicles", tags=["vehicles"])


@router.get("/{vehicle_id}", response_model=VehicleResponse)
def get_vehicle(
    vehicle_id: int = Path(gt=0),
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> VehicleResponse:
    try:
        vehicle = get_user_vehicle_by_id(session, current_user.id, vehicle_id)
    except VehicleAccessDeniedError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to access this vehicle",
        ) from None
    except VehicleNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Vehicle not found",
        ) from None

    return VehicleResponse.model_validate(vehicle)
