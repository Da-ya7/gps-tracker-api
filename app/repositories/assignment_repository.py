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


def get_route_for_selection(session: Session, route_id: int) -> Route | None:
    statement = select(Route).where(Route.id == route_id).with_for_update()
    return session.scalar(statement)


def get_route_vehicles_for_update(
    session: Session,
    route_id: int,
) -> list[Vehicle]:
    statement = (
        select(Vehicle)
        .where(Vehicle.route_id == route_id)
        .order_by(Vehicle.id)
        .with_for_update()
    )
    return list(session.scalars(statement))


def get_assigned_vehicle_ids(
    session: Session,
    vehicle_ids: list[int],
) -> list[int]:
    if not vehicle_ids:
        return []
    statement = (
        select(Assignment.vehicle_id)
        .where(Assignment.vehicle_id.in_(vehicle_ids))
        .with_for_update()
    )
    return list(session.scalars(statement))


def get_assignment_for_user(
    session: Session,
    user_id: int,
) -> Assignment | None:
    return session.scalar(
        select(Assignment).where(Assignment.user_id == user_id)
    )


def get_vehicle_with_user_access(
    session: Session,
    vehicle_id: int,
    user_id: int,
) -> tuple[Vehicle, bool] | None:
    statement = (
        select(Vehicle, Assignment.id)
        .outerjoin(
            Assignment,
            (Assignment.vehicle_id == Vehicle.id)
            & (Assignment.user_id == user_id),
        )
        .where(Vehicle.id == vehicle_id)
    )
    row = session.execute(statement).one_or_none()
    if row is None:
        return None

    vehicle, assignment_id = row
    return vehicle, assignment_id is not None


def create_assignment(session: Session, assignment: Assignment) -> None:
    session.add(assignment)
