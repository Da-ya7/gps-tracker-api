from sqlalchemy import distinct, func, select
from sqlalchemy.orm import Session

from app.models import Route, RoutePoint, Vehicle


def get_route_catalog_rows(
    session: Session,
) -> list[tuple[Route, int, int]]:
    statement = (
        select(
            Route,
            func.count(distinct(RoutePoint.id)),
            func.count(distinct(Vehicle.id)),
        )
        .outerjoin(RoutePoint, RoutePoint.route_id == Route.id)
        .outerjoin(Vehicle, Vehicle.route_id == Route.id)
        .group_by(
            Route.id,
            Route.name,
            Route.description,
            Route.start_name,
            Route.end_name,
        )
        .order_by(Route.name)
    )
    return [
        (route, int(point_count), int(vehicle_count))
        for route, point_count, vehicle_count in session.execute(statement)
    ]
