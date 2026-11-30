from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.models import GPSHistory
from app.repositories.gps_repository import get_gps_history, get_latest_location
from app.services.assignment_service import get_user_vehicle


@dataclass(frozen=True)
class VehicleLocationSnapshot:
    vehicle_id: str
    latitude: float | None
    longitude: float | None
    speed: float | None
    timestamp: datetime | None
    status: str


def get_user_vehicle_location(
    session: Session,
    user_id: int,
    online_threshold_seconds: int,
    now: datetime | None = None,
) -> VehicleLocationSnapshot:
    vehicle = get_user_vehicle(session, user_id)
    latest = get_latest_location(session, vehicle.id)
    if latest is None:
        return VehicleLocationSnapshot(
            vehicle_id=vehicle.code,
            latitude=None,
            longitude=None,
            speed=None,
            timestamp=None,
            status="offline",
        )

    timestamp = latest.ts
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    else:
        timestamp = timestamp.astimezone(timezone.utc)

    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None or current_time.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    current_time = current_time.astimezone(timezone.utc)
    is_online = current_time - timestamp <= timedelta(
        seconds=online_threshold_seconds
    )

    return VehicleLocationSnapshot(
        vehicle_id=vehicle.code,
        latitude=float(latest.lat),
        longitude=float(latest.lng),
        speed=float(latest.speed),
        timestamp=timestamp,
        status="online" if is_online else "offline",
    )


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
