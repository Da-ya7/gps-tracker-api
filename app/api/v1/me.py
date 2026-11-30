from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, get_db
from app.models import User
from app.schemas.route import RouteResponse
from app.schemas.vehicle import VehicleResponse
from app.services.assignment_service import (
    AssignmentNotFoundError,
    get_user_route,
    get_user_vehicle,
)

router = APIRouter(prefix="/me", tags=["my assignment"])


@router.get("/route", response_model=RouteResponse)
def get_my_route(
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> RouteResponse:
    try:
        route = get_user_route(session, current_user.id)
    except AssignmentNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No assignment found for the current user",
        ) from None

    return RouteResponse.model_validate(route)


@router.get("/vehicle", response_model=VehicleResponse)
def get_my_vehicle(
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> VehicleResponse:
    try:
        vehicle = get_user_vehicle(session, current_user.id)
    except AssignmentNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No assignment found for the current user",
        ) from None

    return VehicleResponse.model_validate(vehicle)
