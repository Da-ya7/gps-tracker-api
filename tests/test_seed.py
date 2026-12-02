import pytest
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

import scripts.seed as seed_module
from app.models import Assignment, Route, RoutePoint, User, Vehicle


def test_seed_is_idempotent_and_hashes_environment_password(
    test_engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session_factory = sessionmaker(bind=test_engine, expire_on_commit=False)
    monkeypatch.setattr(seed_module, "SessionLocal", session_factory)
    monkeypatch.setattr(
        seed_module.settings,
        "seed_demo_password",
        SecretStr("UniqueTestSeedPassword!2026"),
    )

    seed_module.seed_data()

    with session_factory() as session:
        route = session.scalar(select(Route).where(Route.name == "Route A"))
        assert route is not None
        route.description = "Outdated route"
        route.start_name = "Old start"
        route.route_points[0].lat = 47.6062
        route.route_points[0].lng = -122.3321
        session.commit()

    seed_module.seed_data()

    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(User)) == 3
        assert session.scalar(select(func.count()).select_from(Route)) == 2
        assert session.scalar(select(func.count()).select_from(RoutePoint)) == 6
        assert session.scalar(select(func.count()).select_from(Vehicle)) == 3
        assert session.scalar(select(func.count()).select_from(Assignment)) == 3
        route_a = session.scalar(select(Route).where(Route.name == "Route A"))
        route_b = session.scalar(select(Route).where(Route.name == "Route B"))
        assert route_a is not None
        assert route_b is not None
        assert session.scalar(
            select(Vehicle.route_id).where(Vehicle.code == "BUS-001")
        ) == route_a.id
        assert session.scalar(
            select(Vehicle.route_id).where(Vehicle.code == "BUS-003")
        ) == route_a.id
        assert session.scalar(
            select(Vehicle.route_id).where(Vehicle.code == "BUS-002")
        ) == route_b.id
        inconsistent_assignment = session.scalar(
            select(Assignment.id)
            .join(Vehicle, Assignment.vehicle_id == Vehicle.id)
            .where(Assignment.route_id != Vehicle.route_id)
        )
        assert inconsistent_assignment is None
        route_a = session.scalar(select(Route).where(Route.name == "Route A"))
        assert route_a is not None
        assert route_a.start_name == "Dr. Kamakshi Memorial Hospital, Pallikaranai"
        assert route_a.end_name == "IIT Madras Research Park, Tharamani"
        assert (
            float(route_a.route_points[0].lat),
            float(route_a.route_points[0].lng),
        ) == (12.949024, 80.209334)
        assert (
            float(route_a.route_points[-1].lat),
            float(route_a.route_points[-1].lng),
        ) == (12.99019, 80.241877)
        route_b = session.scalar(select(Route).where(Route.name == "Route B"))
        assert route_b is not None
        assert route_b.end_name == "Guindy National Park"
        seeded_user = session.scalar(
            select(User).where(User.email == "user1@example.com")
        )
        assert seeded_user is not None
        assert seeded_user.password_hash != "UniqueTestSeedPassword!2026"
        assert seed_module.password_context.verify(
            "UniqueTestSeedPassword!2026",
            seeded_user.password_hash,
        )


def test_seed_refuses_to_create_users_without_configured_password(
    test_engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session_factory = sessionmaker(bind=test_engine, expire_on_commit=False)
    monkeypatch.setattr(seed_module, "SessionLocal", session_factory)
    monkeypatch.setattr(seed_module.settings, "seed_demo_password", None)

    with pytest.raises(RuntimeError, match="SEED_DEMO_PASSWORD"):
        seed_module.seed_data()

    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(User)) == 0
