from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

import app.services.gps_ingest_service as gps_ingest_service
from app.models import GPSHistory, VehicleLatestLocation
from app.repositories.gps_repository import (
    insert_gps_history,
    upsert_latest_location,
)
from app.schemas.gps import GPSData
from app.services.gps_ingest_service import (
    UnknownVehicleError,
    ingest_gps_data,
)


def valid_gps_data(
    *,
    vehicle_id: str = "BUS-001",
    timestamp: datetime | None = None,
    lat: float = 13.0827,
) -> GPSData:
    return GPSData(
        vehicle_id=vehicle_id,
        lat=lat,
        lng=80.2707,
        speed=40.5,
        timestamp=timestamp or datetime.now(timezone.utc),
    )


def test_gps_data_normalizes_timestamp_and_precision() -> None:
    expected_utc = datetime.now(timezone.utc).replace(microsecond=0)
    payload = GPSData(
        vehicle_id=" BUS-001 ",
        lat=13.0827004,
        lng=80.2707004,
        speed=40.504,
        timestamp=expected_utc.astimezone(
            timezone(timedelta(hours=5, minutes=30))
        ),
    )

    assert payload.vehicle_id == "BUS-001"
    assert payload.lat == 13.0827
    assert payload.lng == 80.2707
    assert payload.speed == 40.5
    assert payload.timestamp == expected_utc


@pytest.mark.parametrize(
    "values",
    [
        {"lat": 91},
        {"lng": -181},
        {"speed": -0.1},
        {"speed": float("nan")},
        {"vehicle_id": "   "},
    ],
)
def test_gps_schema_rejects_invalid_values(values: dict[str, object]) -> None:
    payload: dict[str, object] = {
        "vehicle_id": "BUS-001",
        "lat": 13.0,
        "lng": 80.0,
        "speed": 0.0,
        "timestamp": datetime.now(timezone.utc),
    }
    payload.update(values)

    with pytest.raises(ValidationError):
        GPSData.model_validate(payload)


def test_gps_schema_rejects_invalid_timestamp() -> None:
    with pytest.raises(ValidationError):
        GPSData.model_validate(
            {
                "vehicle_id": "BUS-001",
                "lat": 13.0,
                "lng": 80.0,
                "speed": 0.0,
                "timestamp": "not-a-timestamp",
            }
        )


def test_gps_schema_rejects_naive_timestamp() -> None:
    with pytest.raises(ValidationError, match="timestamp must include a timezone"):
        valid_gps_data(timestamp=datetime.now())


def test_gps_schema_rejects_timestamp_too_far_in_future() -> None:
    future = datetime.now(timezone.utc) + timedelta(minutes=10)

    with pytest.raises(ValidationError, match="too far in the future"):
        valid_gps_data(timestamp=future)


def test_unknown_vehicle_is_rejected_without_writing(
    session: Session,
) -> None:
    with pytest.raises(UnknownVehicleError):
        ingest_gps_data(session, valid_gps_data(vehicle_id="BUS-UNKNOWN"))

    assert session.scalar(select(func.count()).select_from(GPSHistory)) == 0


def test_valid_gps_message_inserts_history_and_initial_location(
    session: Session,
    assignment_data: dict[str, dict[str, object]],
) -> None:
    result = ingest_gps_data(session, valid_gps_data())

    history = session.scalars(select(GPSHistory)).all()
    latest = session.get(
        VehicleLatestLocation,
        assignment_data["vehicles"]["BUS-001"].id,
    )
    assert result.history_inserted is True
    assert result.latest_location_updated is True
    assert len(history) == 1
    assert history[0].idempotency_key is not None
    assert latest is not None
    assert latest.lat == Decimal("13.082700")


def test_newer_timestamp_updates_latest_location(
    session: Session,
    assignment_data: dict[str, dict[str, object]],
) -> None:
    now = datetime.now(timezone.utc)
    vehicle_id = assignment_data["vehicles"]["BUS-001"].id
    ingest_gps_data(session, valid_gps_data(timestamp=now - timedelta(seconds=20)))
    newer = valid_gps_data(timestamp=now - timedelta(seconds=10), lat=13.5)

    result = ingest_gps_data(session, newer)

    latest = session.get(VehicleLatestLocation, vehicle_id)
    assert result.latest_location_updated is True
    assert latest is not None
    assert latest.lat == Decimal("13.500000")
    assert latest.ts == newer.timestamp.replace(tzinfo=None)


def test_older_timestamp_never_overwrites_latest_location(
    session: Session,
    assignment_data: dict[str, dict[str, object]],
) -> None:
    now = datetime.now(timezone.utc)
    vehicle_id = assignment_data["vehicles"]["BUS-001"].id
    newer = valid_gps_data(timestamp=now - timedelta(seconds=5), lat=13.5)
    older = valid_gps_data(timestamp=now - timedelta(seconds=15), lat=12.5)
    ingest_gps_data(session, newer)

    result = ingest_gps_data(session, older)

    latest = session.get(VehicleLatestLocation, vehicle_id)
    assert result.history_inserted is True
    assert result.latest_location_updated is False
    assert latest is not None
    assert latest.lat == Decimal("13.500000")
    assert session.scalar(select(func.count()).select_from(GPSHistory)) == 2


def test_duplicate_message_is_idempotent(
    session: Session,
    assignment_data: dict[str, dict[str, object]],
) -> None:
    message = valid_gps_data(timestamp=datetime.now(timezone.utc))
    first = ingest_gps_data(session, message)
    duplicate = ingest_gps_data(session, message)

    assert first.history_inserted is True
    assert duplicate.history_inserted is False
    assert session.scalar(select(func.count()).select_from(GPSHistory)) == 1
    assert session.get(
        VehicleLatestLocation,
        assignment_data["vehicles"]["BUS-001"].id,
    ) is not None


def test_mysql_duplicate_insert_reports_not_inserted() -> None:
    session = Mock()
    session.get_bind.return_value.dialect.name = "mysql"
    session.execute.side_effect = [
        SimpleNamespace(rowcount=0),
        SimpleNamespace(all=lambda: [("Warning", 1062, "duplicate key")]),
    ]

    inserted = insert_gps_history(
        session,
        vehicle_id=1,
        data=valid_gps_data(),
        idempotency_key="same-message",
    )

    assert inserted is False
    assert session.execute.call_count == 2


def test_mysql_ignored_insert_without_duplicate_warning_fails() -> None:
    session = Mock()
    session.get_bind.return_value.dialect.name = "mysql"
    session.execute.side_effect = [
        SimpleNamespace(rowcount=0),
        SimpleNamespace(all=lambda: [("Warning", 3819, "check constraint")]),
    ]

    with pytest.raises(RuntimeError, match="ignored a GPS history insert unexpectedly"):
        insert_gps_history(
            session,
            vehicle_id=1,
            data=valid_gps_data(),
            idempotency_key="invalid-message",
        )


@pytest.mark.parametrize(
    ("previous_timestamp", "rowcount", "expected"),
    [
        (None, 1, True),
        (datetime(2026, 1, 1), 2, True),
        (datetime(2026, 1, 1), 1, False),
    ],
)
def test_mysql_latest_upsert_reports_whether_it_changed(
    previous_timestamp: datetime | None,
    rowcount: int,
    expected: bool,
) -> None:
    session = Mock()
    session.get_bind.return_value.dialect.name = "mysql"
    session.scalar.return_value = previous_timestamp
    session.execute.return_value.rowcount = rowcount

    updated = upsert_latest_location(
        session,
        vehicle_id=1,
        data=valid_gps_data(),
        updated_at=datetime.now(timezone.utc).replace(tzinfo=None),
    )

    assert updated is expected


def test_duplicate_of_pre_migration_history_is_not_added(
    session: Session,
    assignment_data: dict[str, dict[str, object]],
) -> None:
    data = valid_gps_data(timestamp=datetime.now(timezone.utc))
    vehicle_id = assignment_data["vehicles"]["BUS-001"].id
    session.add(
        GPSHistory(
            vehicle_id=vehicle_id,
            lat=data.lat,
            lng=data.lng,
            speed=data.speed,
            ts=data.timestamp.replace(tzinfo=None),
            idempotency_key=None,
        )
    )
    session.commit()

    result = ingest_gps_data(session, data)

    assert result.history_inserted is False
    assert session.scalar(select(func.count()).select_from(GPSHistory)) == 1


def test_database_failure_rolls_back_history_insert(
    session: Session,
    assignment_data: dict[str, dict[str, object]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_latest_upsert(*args: object, **kwargs: object) -> bool:
        raise SQLAlchemyError("simulated database failure")

    monkeypatch.setattr(
        gps_ingest_service,
        "upsert_latest_location",
        fail_latest_upsert,
    )

    with pytest.raises(SQLAlchemyError):
        ingest_gps_data(session, valid_gps_data())

    assert session.scalar(select(func.count()).select_from(GPSHistory)) == 0
    assert session.get(
        VehicleLatestLocation,
        assignment_data["vehicles"]["BUS-001"].id,
    ) is None
