from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256

from sqlalchemy.orm import Session

from app.repositories.gps_repository import (
    get_vehicle_by_code,
    has_legacy_duplicate,
    insert_gps_history,
    upsert_latest_location,
)
from app.schemas.gps import GPSData


class UnknownVehicleError(Exception):
    pass


@dataclass(frozen=True)
class GPSIngestionResult:
    vehicle_id: str
    history_inserted: bool
    latest_location_updated: bool


def _create_idempotency_key(vehicle_id: int, data: GPSData) -> str:
    canonical_message = "|".join(
        (
            str(vehicle_id),
            data.timestamp.isoformat(timespec="milliseconds"),
            f"{data.lat:.6f}",
            f"{data.lng:.6f}",
            f"{data.speed:.2f}",
        )
    )
    return sha256(canonical_message.encode("utf-8")).hexdigest()


def ingest_gps_data(
    session: Session,
    incoming_data: GPSData | dict[str, object],
) -> GPSIngestionResult:
    data_to_validate = (
        incoming_data.model_dump()
        if isinstance(incoming_data, GPSData)
        else incoming_data
    )
    data = GPSData.model_validate(data_to_validate)
    updated_at = datetime.now(timezone.utc).replace(tzinfo=None)

    with session.begin():
        vehicle = get_vehicle_by_code(session, data.vehicle_id)
        if vehicle is None:
            raise UnknownVehicleError(data.vehicle_id)

        idempotency_key = _create_idempotency_key(vehicle.id, data)
        history_inserted = False
        if not has_legacy_duplicate(session, vehicle.id, data):
            history_inserted = insert_gps_history(
                session,
                vehicle.id,
                data,
                idempotency_key,
            )
        latest_updated = upsert_latest_location(
            session,
            vehicle.id,
            data,
            updated_at,
        )

    return GPSIngestionResult(
        vehicle_id=vehicle.code,
        history_inserted=history_inserted,
        latest_location_updated=latest_updated,
    )
