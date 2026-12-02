from collections import Counter

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Assignment, Route, Vehicle
from app.repositories.assignment_repository import (
    create_assignment,
    get_assigned_vehicle_ids,
    get_assignment_for_user,
    get_route_for_user,
    get_route_for_selection,
    get_route_vehicles_for_update,
    get_vehicle_for_user,
    get_vehicle_with_user_access,
)


class AssignmentNotFoundError(Exception):
    pass


class VehicleNotFoundError(Exception):
    pass


class VehicleAccessDeniedError(Exception):
    pass


class RouteNotFoundError(Exception):
    pass


class RouteAlreadySelectedError(Exception):
    pass


class NoVehicleAvailableError(Exception):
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
    result = get_vehicle_with_user_access(session, vehicle_id, user_id)
    if result is None:
        raise VehicleNotFoundError

    vehicle, user_has_assignment = result
    if not user_has_assignment:
        raise VehicleAccessDeniedError
    return vehicle


def assign_user_to_route(
    session: Session,
    user_id: int,
    route_id: int,
) -> tuple[Route, Vehicle]:
    route = get_route_for_selection(session, route_id)
    if route is None:
        session.rollback()
        raise RouteNotFoundError
    if get_assignment_for_user(session, user_id) is not None:
        session.rollback()
        raise RouteAlreadySelectedError
    vehicle = _least_loaded_route_vehicle(session, route_id)
    if vehicle is None:
        session.rollback()
        raise NoVehicleAvailableError
    try:
        create_assignment(
            session,
            Assignment(user_id=user_id, route_id=route_id, vehicle_id=vehicle.id),
        )
        session.commit()
    except IntegrityError:
        session.rollback()
        if get_assignment_for_user(session, user_id) is not None:
            raise RouteAlreadySelectedError from None
        raise
    return route, vehicle


def _least_loaded_route_vehicle(
    session: Session,
    route_id: int,
) -> Vehicle | None:
    vehicles = get_route_vehicles_for_update(session, route_id)
    if not vehicles:
        return None
    vehicle_ids = [vehicle.id for vehicle in vehicles]
    assignment_counts = Counter(
        get_assigned_vehicle_ids(session, vehicle_ids)
    )
    return min(
        vehicles,
        key=lambda vehicle: (assignment_counts[vehicle.id], vehicle.id),
    )
