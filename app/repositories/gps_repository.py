from datetime import datetime

from sqlalchemy import case, select, text
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.models import GPSHistory, Vehicle, VehicleLatestLocation
from app.schemas.gps import GPSData

RECENT_GPS_SPEED_LIMIT = 10


def get_vehicle_by_code(session: Session, vehicle_code: str) -> Vehicle | None:
    return session.scalar(select(Vehicle).where(Vehicle.code == vehicle_code))


def has_legacy_duplicate(
    session: Session,
    vehicle_id: int,
    data: GPSData,
) -> bool:
    statement = (
        select(GPSHistory.id)
        .where(
            GPSHistory.vehicle_id == vehicle_id,
            GPSHistory.lat == data.lat,
            GPSHistory.lng == data.lng,
            GPSHistory.speed == data.speed,
            GPSHistory.ts == data.timestamp.replace(tzinfo=None),
            GPSHistory.idempotency_key.is_(None),
        )
        .limit(1)
    )
    return session.scalar(statement) is not None


def insert_gps_history(
    session: Session,
    vehicle_id: int,
    data: GPSData,
    idempotency_key: str,
) -> bool:
    table = GPSHistory.__table__
    values = {
        "vehicle_id": vehicle_id,
        "lat": data.lat,
        "lng": data.lng,
        "speed": data.speed,
        "ts": data.timestamp.replace(tzinfo=None),
        "idempotency_key": idempotency_key,
    }
    dialect_name = session.get_bind().dialect.name

    if dialect_name == "mysql":
        statement = mysql_insert(table).prefix_with("IGNORE").values(**values)
        result = session.execute(statement)
        if result.rowcount == 1:
            return True

        warnings = session.execute(text("SHOW WARNINGS")).all()
        if result.rowcount == 0 and warnings and all(
            warning[1] == 1062 for warning in warnings
        ):
            return False
        raise RuntimeError("MySQL ignored a GPS history insert unexpectedly")
    elif dialect_name == "sqlite":
        statement = sqlite_insert(table).values(**values)
        statement = statement.on_conflict_do_nothing(
            index_elements=[table.c.idempotency_key]
        )
    else:
        raise NotImplementedError(
            f"Idempotent GPS history inserts are not supported for {dialect_name}"
        )

    result = session.execute(statement)
    return result.rowcount == 1


def get_latest_location(
    session: Session,
    vehicle_id: int,
) -> VehicleLatestLocation | None:
    return session.get(VehicleLatestLocation, vehicle_id)


def get_recent_gps_speeds(
    session: Session,
    vehicle_id: int,
    since_timestamp: datetime,
    until_timestamp: datetime,
) -> list[float]:
    statement = (
        select(GPSHistory.speed)
        .where(
            GPSHistory.vehicle_id == vehicle_id,
            GPSHistory.ts >= since_timestamp,
            GPSHistory.ts <= until_timestamp,
        )
        .order_by(GPSHistory.ts.desc(), GPSHistory.id.desc())
        .limit(RECENT_GPS_SPEED_LIMIT)
    )
    return [float(speed) for speed in session.scalars(statement)]


def upsert_latest_location(
    session: Session,
    vehicle_id: int,
    data: GPSData,
    updated_at: datetime,
) -> bool:
    table = VehicleLatestLocation.__table__
    timestamp = data.timestamp.replace(tzinfo=None)
    values = {
        "vehicle_id": vehicle_id,
        "lat": data.lat,
        "lng": data.lng,
        "speed": data.speed,
        "ts": timestamp,
        "updated_at": updated_at,
    }
    dialect_name = session.get_bind().dialect.name

    if dialect_name == "mysql":
        previous_timestamp = session.scalar(
            select(table.c.ts).where(table.c.vehicle_id == vehicle_id)
        )
        statement = mysql_insert(table).values(**values)
        incoming = statement.inserted
        statement = statement.on_duplicate_key_update(
            lat=case(
                (incoming.ts > table.c.ts, incoming.lat),
                else_=table.c.lat,
            ),
            lng=case(
                (incoming.ts > table.c.ts, incoming.lng),
                else_=table.c.lng,
            ),
            speed=case(
                (incoming.ts > table.c.ts, incoming.speed),
                else_=table.c.speed,
            ),
            updated_at=case(
                (incoming.ts > table.c.ts, incoming.updated_at),
                else_=table.c.updated_at,
            ),
            ts=case(
                (incoming.ts > table.c.ts, incoming.ts),
                else_=table.c.ts,
            ),
        )
        result = session.execute(statement)
        return result.rowcount == 2 or (
            previous_timestamp is None and result.rowcount == 1
        )
    elif dialect_name == "sqlite":
        statement = sqlite_insert(table).values(**values)
        incoming = statement.excluded
        statement = statement.on_conflict_do_update(
            index_elements=[table.c.vehicle_id],
            set_={
                "lat": incoming.lat,
                "lng": incoming.lng,
                "speed": incoming.speed,
                "ts": incoming.ts,
                "updated_at": incoming.updated_at,
            },
            where=incoming.ts > table.c.ts,
        )
    else:
        raise NotImplementedError(
            f"Atomic latest-location upserts are not supported for {dialect_name}"
        )

    result = session.execute(statement)
    return result.rowcount > 0


def get_gps_history(
    session: Session,
    vehicle_id: int,
    from_timestamp: datetime | None,
    to_timestamp: datetime | None,
    limit: int,
    offset: int,
) -> list[GPSHistory]:
    statement = select(GPSHistory).where(GPSHistory.vehicle_id == vehicle_id)
    if from_timestamp is not None:
        statement = statement.where(GPSHistory.ts >= from_timestamp)
    if to_timestamp is not None:
        statement = statement.where(GPSHistory.ts <= to_timestamp)

    statement = (
        statement.order_by(GPSHistory.ts.asc(), GPSHistory.id.asc())
        .limit(limit)
        .offset(offset)
    )
    return list(session.scalars(statement))
