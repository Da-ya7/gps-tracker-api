from sqlalchemy.orm import Session

from app.models import Route, Vehicle
from app.repositories.assignment_repository import (
    get_route_for_user,
    get_vehicle_for_user,
    get_vehicle_with_assigned_user,
)


class AssignmentNotFoundError(Exception):
    pass


class VehicleNotFoundError(Exception):
    pass


class VehicleAccessDeniedError(Exception):
    pass


def get_user_route(session: Session, user_id: int) -> Route:
    route = get_route_for_user(session, user_id)
    if route is None:
        raise AssignmentNotFoundError
    return route


def get_user_vehicle(session: Session, user_id: int) -> Vehicle:
    vehicle = get_vehicle_for_user(session, user_id)
    if vehicle is None:
        raise AssignmentNotFoundError
    return vehicle


def get_user_vehicle_by_id(
    session: Session,
    user_id: int,
    vehicle_id: int,
) -> Vehicle:
    result = get_vehicle_with_assigned_user(session, vehicle_id)
    if result is None:
        raise VehicleNotFoundError

    vehicle, assigned_user_id = result
    if assigned_user_id != user_id:
        raise VehicleAccessDeniedError
    return vehicle
