from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import Assignment, Route, Vehicle


def get_route_for_user(session: Session, user_id: int) -> Route | None:
    statement = (
        select(Route)
        .join(Assignment, Assignment.route_id == Route.id)
        .where(Assignment.user_id == user_id)
        .options(selectinload(Route.route_points))
    )
    return session.scalar(statement)


def get_vehicle_for_user(session: Session, user_id: int) -> Vehicle | None:
    statement = (
        select(Vehicle)
        .join(Assignment, Assignment.vehicle_id == Vehicle.id)
        .where(Assignment.user_id == user_id)
    )
    return session.scalar(statement)


def get_vehicle_with_assigned_user(
    session: Session,
    vehicle_id: int,
) -> tuple[Vehicle, int | None] | None:
    statement = (
        select(Vehicle, Assignment.user_id)
        .outerjoin(Assignment, Assignment.vehicle_id == Vehicle.id)
        .where(Vehicle.id == vehicle_id)
    )
    row = session.execute(statement).one_or_none()
    if row is None:
        return None

    vehicle, assigned_user_id = row
    return vehicle, assigned_user_id
