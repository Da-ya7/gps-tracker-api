from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

import app.main as main_module


class _HealthyConnection:
    def __enter__(self) -> "_HealthyConnection":
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def execute(self, statement: object) -> int:
        return 1


class _Engine:
    def __init__(self, database_available: bool) -> None:
        self.database_available = database_available

    def dispose(self) -> None:
        pass

    def connect(self) -> _HealthyConnection:
        if not self.database_available:
            raise SQLAlchemyError("database unavailable")
        return _HealthyConnection()


@pytest.mark.parametrize(
    ("database_available", "mqtt_available", "expected_status"),
    [
        (True, True, 200),
        (False, True, 503),
        (True, False, 503),
        (False, False, 503),
    ],
)
def test_readiness_requires_database_and_mqtt(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    database_available: bool,
    mqtt_available: bool,
    expected_status: int,
) -> None:
    monkeypatch.setattr(
        main_module,
        "engine",
        _Engine(database_available),
    )
    client.app.state.mqtt_subscriber = SimpleNamespace(
        is_connected=lambda: mqtt_available
    )

    response = client.get("/health/ready")

    assert response.status_code == expected_status
    assert response.json()["database"] == (
        "connected" if database_available else "disconnected"
    )
    assert response.json()["mqtt"] == (
        "connected" if mqtt_available else "disconnected"
    )


def test_health_alias_is_dependency_readiness(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(main_module, "engine", _Engine(True))
    client.app.state.mqtt_subscriber = SimpleNamespace(
        is_connected=lambda: True
    )

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "healthy",
        "database": "connected",
        "mqtt": "connected",
    }


def test_liveness_does_not_depend_on_external_services(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(main_module, "engine", _Engine(False))
    client.app.state.mqtt_subscriber = SimpleNamespace(
        is_connected=lambda: False
    )

    response = client.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "alive"}
