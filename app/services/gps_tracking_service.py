from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.models import GPSHistory, VehicleLatestLocation
from app.repositories.assignment_repository import get_route_for_user
from app.repositories.gps_repository import (
    get_gps_history,
    get_latest_location,
    get_recent_gps_speeds,
)
from app.services.assignment_service import get_user_vehicle
from app.services.route_progress_service import (
    RouteProgressMetrics,
    calculate_route_progress,
)

RECENT_SPEED_WINDOW = timedelta(minutes=5)
MIN_USABLE_SPEED_KMH = 2.0


@dataclass(frozen=True)
class VehicleLocationSnapshot:
    vehicle_id: str
    latitude: float | None
    longitude: float | None
    speed: float | None
    timestamp: datetime | None
    status: str
    route_progress: RouteProgressMetrics | None = None


def get_user_vehicle_location(
    session: Session,
    user_id: int,
    online_threshold_seconds: int,
    now: datetime | None = None,
    off_route_threshold_m: float = 150.0,
    arrival_threshold_km: float = 0.1,
) -> VehicleLocationSnapshot:
    vehicle = get_user_vehicle(session, user_id)
    latest = get_latest_location(session, vehicle.id)
    if latest is None:
        return _offline_snapshot(vehicle.code)
    timestamp = _normalize_timestamp(latest.ts)
    current_time = _normalize_now(now)
    is_online = current_time - timestamp <= timedelta(
        seconds=online_threshold_seconds
    )
    route_progress = (
        _get_route_progress(
            session,
            user_id,
            vehicle.id,
            latest,
            current_time,
            off_route_threshold_m,
            arrival_threshold_km,
        )
        if is_online
        else None
    )
    return VehicleLocationSnapshot(
        vehicle_id=vehicle.code,
        latitude=float(latest.lat),
        longitude=float(latest.lng),
        speed=float(latest.speed),
        timestamp=timestamp,
        status="online" if is_online else "offline",
        route_progress=route_progress,
    )


def _offline_snapshot(vehicle_code: str) -> VehicleLocationSnapshot:
    return VehicleLocationSnapshot(
        vehicle_id=vehicle_code,
        latitude=None,
        longitude=None,
        speed=None,
        timestamp=None,
        status="offline",
    )


def _normalize_timestamp(timestamp: datetime) -> datetime:
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        return timestamp.replace(tzinfo=timezone.utc)
    return timestamp.astimezone(timezone.utc)


def _normalize_now(now: datetime | None) -> datetime:
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None or current_time.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    return current_time.astimezone(timezone.utc)


def _get_route_progress(
    session: Session,
    user_id: int,
    vehicle_id: int,
    latest: VehicleLatestLocation,
    current_time: datetime,
    off_route_threshold_m: float,
    arrival_threshold_km: float,
) -> RouteProgressMetrics | None:
    route = get_route_for_user(session, user_id)
    if route is None or len(route.route_points) < 2:
        return None
    recent_speeds = get_recent_gps_speeds(
        session,
        vehicle_id,
        current_time.replace(tzinfo=None) - RECENT_SPEED_WINDOW,
        current_time.replace(tzinfo=None),
    )
    usable_speeds = [
        speed for speed in recent_speeds if speed >= MIN_USABLE_SPEED_KMH
    ]
    average_speed = (
        sum(usable_speeds) / len(usable_speeds)
        if usable_speeds
        else _usable_speed(float(latest.speed))
    )
    return calculate_route_progress(
        [(float(point.lat), float(point.lng)) for point in route.route_points],
        float(latest.lat),
        float(latest.lng),
        average_speed,
        off_route_threshold_m,
        arrival_threshold_km,
        current_time,
    )


def _usable_speed(speed: float) -> float | None:
    return speed if speed >= MIN_USABLE_SPEED_KMH else None


def get_user_vehicle_history(
    session: Session,
    user_id: int,
    from_timestamp: datetime | None,
    to_timestamp: datetime | None,
    limit: int,
    offset: int,
) -> list[GPSHistory]:
    vehicle = get_user_vehicle(session, user_id)
    return get_gps_history(
        session,
        vehicle.id,
        from_timestamp,
        to_timestamp,
        limit,
        offset,
    )
