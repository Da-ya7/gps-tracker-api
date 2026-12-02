from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, get_db
from app.core.config import settings
from app.models import User
from app.schemas.gps import (
    GPSHistoryItem,
    GPSHistoryResponse,
    RouteProgress,
    VehicleLocationResponse,
)
from app.schemas.assignment import AssignmentResponse, RouteSelectionRequest
from app.schemas.route import RouteResponse
from app.schemas.vehicle import VehicleResponse
from app.services.assignment_service import (
    AssignmentNotFoundError,
    NoVehicleAvailableError,
    RouteAlreadySelectedError,
    RouteNotFoundError,
    assign_user_to_route,
    get_user_route,
    get_user_vehicle,
)
from app.services.gps_tracking_service import (
    get_user_vehicle_history,
    get_user_vehicle_location,
)
router = APIRouter(prefix="/me", tags=["my assignment"])


def _to_utc_naive(value: datetime, parameter_name: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"{parameter_name} must include a timezone",
        )
    return value.astimezone(timezone.utc).replace(tzinfo=None)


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


@router.post(
    "/assignment",
    response_model=AssignmentResponse,
    status_code=status.HTTP_201_CREATED,
)
def select_my_route(
    selection: RouteSelectionRequest,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> AssignmentResponse:
    try:
        route, vehicle = assign_user_to_route(
            session,
            current_user.id,
            selection.route_id,
        )
    except RouteNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Route not found",
        ) from None
    except RouteAlreadySelectedError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Route already selected",
        ) from None
    except NoVehicleAvailableError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No vehicle available for this route",
        ) from None

    return AssignmentResponse(
        route=RouteResponse.model_validate(route),
        vehicle=VehicleResponse.model_validate(vehicle),
    )


@router.get(
    "/vehicle/location",
    response_model=VehicleLocationResponse,
)
def get_my_vehicle_location(
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> VehicleLocationResponse:
    try:
        location = get_user_vehicle_location(
            session,
            current_user.id,
            settings.gps_online_threshold_seconds,
            off_route_threshold_m=settings.route_off_route_threshold_m,
            arrival_threshold_km=settings.route_arrival_threshold_km,
        )
    except AssignmentNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No assignment found for the current user",
        ) from None

    return VehicleLocationResponse(
        vehicle_id=location.vehicle_id,
        latitude=location.latitude,
        longitude=location.longitude,
        speed=location.speed,
        timestamp=location.timestamp,
        status=location.status,
        route_progress=(
            RouteProgress.model_validate(
                location.route_progress,
                from_attributes=True,
            )
            if location.route_progress is not None
            else None
        ),
    )


@router.get(
    "/vehicle/history",
    response_model=GPSHistoryResponse,
)
def get_my_vehicle_history(
    from_timestamp: datetime | None = Query(default=None, alias="from"),
    to_timestamp: datetime | None = Query(default=None, alias="to"),
    limit: int = Query(default=100, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_db),
) -> GPSHistoryResponse:
    from_utc = (
        _to_utc_naive(from_timestamp, "from")
        if from_timestamp is not None
        else None
    )
    to_utc = (
        _to_utc_naive(to_timestamp, "to")
        if to_timestamp is not None
        else None
    )
    if from_utc is not None and to_utc is not None and from_utc > to_utc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="'from' must be earlier than or equal to 'to'",
        )

    try:
        records = get_user_vehicle_history(
            session,
            current_user.id,
            from_utc,
            to_utc,
            limit,
            offset,
        )
    except AssignmentNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No assignment found for the current user",
        ) from None

    return GPSHistoryResponse(
        items=[GPSHistoryItem.model_validate(record) for record in records],
        limit=limit,
        offset=offset,
    )
