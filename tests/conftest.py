from collections.abc import Generator
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import BigInteger, create_engine, event
from sqlalchemy.dialects.mysql import DATETIME
from sqlalchemy.engine import Engine
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.deps import get_db
from app.db.base import Base
import app.main as main_module
from app.models import Assignment, Route, RoutePoint, User, Vehicle


@compiles(DATETIME, "sqlite")
def compile_mysql_datetime_for_sqlite(
    element: DATETIME,
    compiler: object,
    **kwargs: object,
) -> str:
    return "DATETIME"


@compiles(BigInteger, "sqlite")
def compile_bigint_for_sqlite(element: BigInteger, compiler: object, **kwargs: object) -> str:
    return "INTEGER"


@pytest.fixture
def test_engine() -> Generator[Engine, None, None]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def enable_sqlite_foreign_keys(dbapi_connection: object, connection_record: object) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def session(test_engine: Engine) -> Generator[Session, None, None]:
    factory = sessionmaker(bind=test_engine, expire_on_commit=False)
    with factory() as db_session:
        yield db_session


@pytest.fixture
def assignment_data(session: Session) -> dict[str, dict[str, object]]:
    users = {
        "user1": User(
            email="user1@example.com",
            password_hash="unused-test-hash",
            name="User One",
        ),
        "user2": User(
            email="user2@example.com",
            password_hash="unused-test-hash",
            name="User Two",
        ),
        "user3": User(
            email="user3@example.com",
            password_hash="unused-test-hash",
            name="User Three",
        ),
    }
    routes = {
        "A": Route(
            name="Route A",
            description="Test route A",
            start_name="Start A",
            end_name="End A",
        ),
        "B": Route(
            name="Route B",
            description="Test route B",
            start_name="Start B",
            end_name="End B",
        ),
    }
    vehicles = {
        "BUS-001": Vehicle(
            code="BUS-001",
            plate="TEST-001",
            mqtt_id="test-001",
            route=routes["A"],
        ),
        "BUS-002": Vehicle(
            code="BUS-002",
            plate="TEST-002",
            mqtt_id="test-002",
            route=routes["B"],
        ),
        "BUS-003": Vehicle(
            code="BUS-003",
            plate="TEST-003",
            mqtt_id="test-003",
            route=routes["A"],
        ),
    }
    session.add_all([*users.values(), *routes.values(), *vehicles.values()])
    session.flush()

    route_points = [
        RoutePoint(
            route_id=routes["A"].id,
            seq=3,
            lat=Decimal("13.080000"),
            lng=Decimal("80.270000"),
        ),
        RoutePoint(
            route_id=routes["A"].id,
            seq=1,
            lat=Decimal("13.082700"),
            lng=Decimal("80.270700"),
        ),
        RoutePoint(
            route_id=routes["A"].id,
            seq=2,
            lat=Decimal("13.056900"),
            lng=Decimal("80.242500"),
        ),
        RoutePoint(
            route_id=routes["B"].id,
            seq=2,
            lat=Decimal("12.970000"),
            lng=Decimal("80.250000"),
        ),
        RoutePoint(
            route_id=routes["B"].id,
            seq=1,
            lat=Decimal("12.980000"),
            lng=Decimal("80.260000"),
        ),
    ]
    session.add_all(route_points)
    session.add_all(
        [
            Assignment(
                user=users["user1"],
                route=routes["A"],
                vehicle=vehicles["BUS-001"],
            ),
            Assignment(
                user=users["user2"],
                route=routes["B"],
                vehicle=vehicles["BUS-002"],
            ),
            Assignment(
                user=users["user3"],
                route=routes["A"],
                vehicle=vehicles["BUS-003"],
            ),
        ]
    )
    session.commit()
    return {"users": users, "routes": routes, "vehicles": vehicles}


@pytest.fixture
def client(
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[TestClient, None, None]:
    monkeypatch.setattr(main_module.settings, "app_env", "test")

    class DisabledMQTTSubscriber:
        def start(self) -> None:
            pass

        def stop(self) -> None:
            pass

    monkeypatch.setattr(
        main_module,
        "MQTTGPSSubscriber",
        DisabledMQTTSubscriber,
    )

    def override_get_db() -> Generator[Session, None, None]:
        yield session

    main_module.app.dependency_overrides[get_db] = override_get_db
    with TestClient(main_module.app) as test_client:
        yield test_client
    main_module.app.dependency_overrides.clear()
