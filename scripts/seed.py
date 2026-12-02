import logging
from decimal import Decimal
from typing import TypedDict

from passlib.context import CryptContext
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import SessionLocal
from app.models import Assignment, Route, RoutePoint, User, Vehicle

password_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
logger = logging.getLogger(__name__)


class RouteSeedData(TypedDict):
    name: str
    description: str
    start_name: str
    end_name: str
    points: tuple[tuple[Decimal, Decimal], ...]


USER_DATA = (
    ("user1@example.com", "Demo User 1"),
    ("user2@example.com", "Demo User 2"),
    ("user3@example.com", "Demo User 3"),
)

ROUTE_DATA: tuple[RouteSeedData, ...] = (
    {
        "name": "Route A",
        "description": (
            "Dr. Kamakshi Memorial Hospital, Pallikaranai to IIT Madras Research "
            "Park, No. 11, First Floor, E-Block, Kanagam Road, Tharamani"
        ),
        "start_name": "Dr. Kamakshi Memorial Hospital, Pallikaranai",
        "end_name": "IIT Madras Research Park, Tharamani",
        "points": (
            (Decimal("12.949024"), Decimal("80.209334")),
            (Decimal("12.969600"), Decimal("80.225600")),
            (Decimal("12.990190"), Decimal("80.241877")),
        ),
    },
    {
        "name": "Route B",
        "description": "Chennai Central to Guindy National Park",
        "start_name": "Chennai Central",
        "end_name": "Guindy National Park",
        "points": (
            (Decimal("13.082700"), Decimal("80.270700")),
            (Decimal("13.040500"), Decimal("80.251000")),
            (Decimal("13.006700"), Decimal("80.220600")),
        ),
    },
)

VEHICLE_DATA = (
    ("BUS-001", "DEMO-001", "gps-bus-001", "Route A"),
    ("BUS-002", "DEMO-002", "gps-bus-002", "Route B"),
    ("BUS-003", "DEMO-003", "gps-bus-003", "Route A"),
)


def get_or_create_user(
    session: Session,
    email: str,
    name: str,
    seed_password: str | None,
) -> User:
    user = session.scalar(select(User).where(User.email == email))
    if user is None:
        if (
            seed_password is None
            or seed_password.startswith("replace_with_")
            or not 12 <= len(seed_password.encode("utf-8")) <= 72
        ):
            raise RuntimeError(
                "Set SEED_DEMO_PASSWORD to a unique password of 12 to 72 UTF-8 bytes "
                "before creating demo users"
            )
        user = User(
            email=email,
            password_hash=password_context.hash(seed_password),
            name=name,
        )
        session.add(user)
        session.flush()
    return user


def get_or_create_route(session: Session, route_data: RouteSeedData) -> Route:
    route = session.scalar(
        select(Route).where(Route.name == route_data["name"])
    )
    if route is None:
        route = Route(
            name=route_data["name"],
            description=route_data["description"],
            start_name=route_data["start_name"],
            end_name=route_data["end_name"],
        )
        session.add(route)
        session.flush()
    else:
        route.description = route_data["description"]
        route.start_name = route_data["start_name"]
        route.end_name = route_data["end_name"]
    return route


def get_or_create_vehicle(
    session: Session,
    code: str,
    plate: str,
    mqtt_id: str,
    route: Route,
) -> Vehicle:
    vehicle = session.scalar(select(Vehicle).where(Vehicle.code == code))
    if vehicle is None:
        vehicle = Vehicle(
            code=code,
            plate=plate,
            mqtt_id=mqtt_id,
            route=route,
        )
        session.add(vehicle)
        session.flush()
    else:
        vehicle.route = route
    return vehicle


def seed_data() -> None:
    seed_password = (
        settings.seed_demo_password.get_secret_value()
        if settings.seed_demo_password is not None
        else None
    )
    with SessionLocal() as session:
        with session.begin():
            users = {
                email: get_or_create_user(session, email, name, seed_password)
                for email, name in USER_DATA
            }
            routes = {
                str(route_data["name"]): get_or_create_route(session, route_data)
                for route_data in ROUTE_DATA
            }
            vehicles = {
                code: get_or_create_vehicle(
                    session,
                    code,
                    plate,
                    mqtt_id,
                    routes[route_name],
                )
                for code, plate, mqtt_id, route_name in VEHICLE_DATA
            }

            for route_data in ROUTE_DATA:
                route = routes[str(route_data["name"])]
                for sequence, (latitude, longitude) in enumerate(
                    route_data["points"],
                    start=1,
                ):
                    point = session.scalar(
                        select(RoutePoint).where(
                            RoutePoint.route_id == route.id,
                            RoutePoint.seq == sequence,
                        )
                    )
                    if point is None:
                        session.add(
                            RoutePoint(
                                route=route,
                                seq=sequence,
                                lat=latitude,
                                lng=longitude,
                            )
                        )
                    else:
                        point.lat = latitude
                        point.lng = longitude

            assignment_data = (
                ("user1@example.com", "Route A", "BUS-001"),
                ("user2@example.com", "Route B", "BUS-002"),
                ("user3@example.com", "Route A", "BUS-003"),
            )
            for email, route_name, vehicle_code in assignment_data:
                user = users[email]
                route = routes[route_name]
                vehicle = vehicles[vehicle_code]
                assignment = session.scalar(
                    select(Assignment).where(Assignment.user_id == user.id)
                )
                if assignment is None:
                    session.add(
                        Assignment(user=user, route=route, vehicle=vehicle)
                    )
                elif (
                    assignment.route_id != route.id
                    or assignment.vehicle_id != vehicle.id
                ):
                    raise ValueError(
                        f"Seed assignment for {email} conflicts with existing data"
                    )

    logger.info(
        "Seed data is ready: 3 users, 2 routes, 3 vehicles, "
        "3 assignments, and 6 route points."
    )


if __name__ == "__main__":
    seed_data()
