import json
import logging
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

import app.main as main_module
import app.mqtt.subscriber as subscriber_module
from app.models import GPSHistory
from app.mqtt.subscriber import MQTTGPSSubscriber, parse_gps_message


def valid_payload(vehicle_id: str = "BUS-001") -> bytes:
    return json.dumps(
        {
            "vehicle_id": vehicle_id,
            "lat": 13.0827,
            "lng": 80.2707,
            "speed": 40.5,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
    ).encode("utf-8")


def test_parse_valid_mqtt_topic_and_payload() -> None:
    data = parse_gps_message(
        "vehicles/BUS-001/gps",
        valid_payload(),
    )

    assert data.vehicle_id == "BUS-001"
    assert data.lat == 13.0827


@pytest.mark.parametrize(
    "topic,payload",
    [
        ("vehicles/BUS-001/status", valid_payload()),
        ("vehicles/BUS-001/gps/extra", valid_payload()),
        ("vehicles/BUS-001/gps", valid_payload("BUS-002")),
        ("vehicles/BUS-001/gps", b"{bad json"),
        (
            "vehicles/BUS-001/gps",
            json.dumps(
                {
                    "vehicle_id": "BUS-001",
                    "lat": 100,
                    "lng": 80,
                    "speed": 10,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }
            ).encode(),
        ),
    ],
    ids=["invalid-topic", "extra-topic-segment", "vehicle-mismatch", "bad-json", "invalid-gps"],
)
def test_parse_rejects_invalid_mqtt_messages(topic: str, payload: bytes) -> None:
    with pytest.raises((ValueError, json.JSONDecodeError)):
        parse_gps_message(topic, payload)


def test_mqtt_callback_ingests_message_using_its_own_session(
    test_engine,
    assignment_data: dict[str, dict[str, object]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session_factory = sessionmaker(bind=test_engine, expire_on_commit=False)
    monkeypatch.setattr(subscriber_module, "SessionLocal", session_factory)
    message = SimpleNamespace(
        topic="vehicles/BUS-001/gps",
        payload=valid_payload(),
    )

    MQTTGPSSubscriber._on_message(Mock(), None, message)

    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(GPSHistory)) == 1


def test_mqtt_callback_rejects_unknown_vehicle_without_raising(
    test_engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session_factory = sessionmaker(bind=test_engine, expire_on_commit=False)
    monkeypatch.setattr(subscriber_module, "SessionLocal", session_factory)
    message = SimpleNamespace(
        topic="vehicles/BUS-UNKNOWN/gps",
        payload=valid_payload("BUS-UNKNOWN"),
    )

    MQTTGPSSubscriber._on_message(Mock(), None, message)

    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(GPSHistory)) == 0


def test_mqtt_callback_rejects_malformed_message_without_raising(
    test_engine,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    session_factory = sessionmaker(bind=test_engine, expire_on_commit=False)
    monkeypatch.setattr(subscriber_module, "SessionLocal", session_factory)
    message = SimpleNamespace(
        topic="vehicles/BUS-001/gps",
        payload=json.dumps(
            {
                "vehicle_id": "BUS-001",
                "lat": "PRIVATE_COORDINATE_SENTINEL",
                "lng": 80.2707,
                "speed": 40.5,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        ).encode(),
    )

    with caplog.at_level(logging.WARNING):
        MQTTGPSSubscriber._on_message(Mock(), None, message)

    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(GPSHistory)) == 0
    assert "PRIVATE_COORDINATE_SENTINEL" not in caplog.text


def test_subscriber_start_and_stop_are_idempotent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_client = Mock()
    monkeypatch.setattr(
        subscriber_module.mqtt,
        "Client",
        lambda **kwargs: fake_client,
    )
    subscriber = MQTTGPSSubscriber()

    subscriber.start()
    subscriber.start()
    subscriber.stop()
    subscriber.stop()

    fake_client.connect_async.assert_called_once()
    fake_client.loop_start.assert_called_once()
    fake_client.disconnect.assert_called_once()
    fake_client.loop_stop.assert_called_once()


def test_subscriber_connection_failure_does_not_escape(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_client = Mock()
    fake_client.connect_async.side_effect = OSError("broker unavailable")
    monkeypatch.setattr(
        subscriber_module.mqtt,
        "Client",
        lambda **kwargs: fake_client,
    )
    subscriber = MQTTGPSSubscriber()

    subscriber.start()
    subscriber.stop()

    fake_client.loop_start.assert_not_called()


def test_fastapi_lifespan_starts_and_stops_subscriber(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    subscriber = Mock()
    monkeypatch.setattr(
        main_module,
        "MQTTGPSSubscriber",
        lambda: subscriber,
    )

    with TestClient(main_module.app):
        pass

    subscriber.start.assert_called_once()
    subscriber.stop.assert_called_once()
