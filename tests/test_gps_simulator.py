import json
import logging
import threading
from collections.abc import Callable
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from sqlalchemy.orm import Session

import scripts.gps_simulator as simulator
from app.models import Assignment, Route, RoutePoint, User, Vehicle
from app.schemas.gps import GPSData
from scripts.gps_simulator import (
    Coordinate,
    MQTTPublisher,
    RouteMotion,
    build_gps_message,
    distance_for_speed_km,
    haversine_distance_km,
    load_vehicle_routes,
    start_vehicle_workers,
)


def test_vehicle_routes_load_route_points_in_sequence(
    session: Session,
    assignment_data: dict[str, dict[str, object]],
) -> None:
    simulations = load_vehicle_routes(session)
    bus_one = next(item for item in simulations if item.vehicle_code == "BUS-001")

    assert bus_one.route_points == (
        Coordinate(13.0827, 80.2707),
        Coordinate(13.0569, 80.2425),
        Coordinate(13.08, 80.27),
    )


@pytest.mark.parametrize("point_count", [0, 1])
def test_vehicle_with_insufficient_route_points_is_skipped(
    session: Session,
    caplog: pytest.LogCaptureFixture,
    point_count: int,
) -> None:
    user = User(
        email="no-route-points@example.com",
        password_hash="unused-test-hash",
        name="No Route Points",
    )
    route = Route(
        name="Incomplete route",
        description="A route with one point",
        start_name="Start",
        end_name="End",
    )
    vehicle = Vehicle(
        code="BUS-INCOMPLETE",
        plate="TEST-INCOMPLETE",
        mqtt_id="test-incomplete",
        route=route,
    )
    session.add_all((user, route, vehicle))
    session.flush()
    for sequence in range(1, point_count + 1):
        session.add(
            RoutePoint(
                route_id=route.id,
                seq=sequence,
                lat=13.0,
                lng=80.0,
            )
        )
    session.add(
        Assignment(
            user_id=user.id,
            route_id=route.id,
            vehicle_id=vehicle.id,
        )
    )
    session.commit()

    with caplog.at_level(logging.WARNING):
        simulations = load_vehicle_routes(session)

    assert "BUS-INCOMPLETE" not in {item.vehicle_code for item in simulations}
    assert "fewer than two route points" in caplog.text


def test_route_motion_interpolates_between_points_and_loops() -> None:
    points = (Coordinate(0, 0), Coordinate(0, 1))
    first_segment_km = haversine_distance_km(points[0], points[1])
    motion = RouteMotion(points)

    midpoint = motion.advance(first_segment_km / 2)

    assert midpoint.latitude == pytest.approx(0)
    assert midpoint.longitude == pytest.approx(0.5)
    looped = motion.advance(first_segment_km * 1.5)
    assert looped.latitude == pytest.approx(0)
    assert looped.longitude == pytest.approx(0)


def test_speed_and_elapsed_time_produce_distance() -> None:
    assert distance_for_speed_km(36, 10) == pytest.approx(0.1)


def test_gps_message_matches_phase_five_topic_and_schema() -> None:
    timestamp = datetime.now(timezone.utc)
    topic, payload = build_gps_message(
        "BUS-001",
        Coordinate(13.0827, 80.2707),
        40.5,
        timestamp,
    )

    assert topic == "vehicles/BUS-001/gps"
    parsed = GPSData.model_validate(json.loads(payload))
    assert parsed.vehicle_id == "BUS-001"
    assert parsed.lat == 13.0827
    assert parsed.lng == 80.2707
    assert parsed.speed == 40.5
    assert parsed.timestamp.tzinfo is not None


def test_sigterm_requests_graceful_simulator_shutdown(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    handlers: dict[int, Callable[[int, object], None]] = {}

    def capture_handler(
        signum: int,
        handler: Callable[[int, object], None],
    ) -> None:
        handlers[signum] = handler

    monkeypatch.setattr(
        simulator.signal,
        "signal",
        capture_handler,
    )
    stop_event = threading.Event()

    simulator._install_termination_handler(stop_event)

    with caplog.at_level(logging.INFO):
        handlers[simulator.signal.SIGTERM](simulator.signal.SIGTERM, None)

    assert stop_event.is_set()
    assert "stopping GPS simulator" in caplog.text


def test_simulator_does_not_log_gps_coordinates(
    caplog: pytest.LogCaptureFixture,
) -> None:
    stop_event = threading.Event()

    class _Publisher:
        def publish(self, topic: str, payload: str) -> bool:
            stop_event.set()
            return True

    simulation = simulator.VehicleSimulation(
        "BUS-001",
        (Coordinate(13.0827, 80.2707), Coordinate(13.0569, 80.2425)),
    )
    with caplog.at_level(logging.DEBUG):
        simulator.simulate_vehicle(
            simulation,
            _Publisher(),
            stop_event,
            publish_interval_seconds=1,
            minimum_speed_kmh=40,
            maximum_speed_kmh=40,
        )

    assert "Published GPS for BUS-001 at " not in caplog.text
    assert "Published GPS update for vehicle BUS-001" in caplog.text


def test_message_rejects_timezone_naive_timestamp() -> None:
    with pytest.raises(ValueError, match="timestamp must include a timezone"):
        build_gps_message(
            "BUS-001",
            Coordinate(13.0, 80.0),
            20,
            datetime(2026, 12, 1),
        )


def test_workers_simulate_multiple_vehicles_concurrently(
    session: Session,
    assignment_data: dict[str, dict[str, object]],
) -> None:
    simulations = load_vehicle_routes(session)
    stop_event = threading.Event()
    lock = threading.Lock()
    published_codes: set[str] = set()

    class FakePublisher:
        def publish(self, topic: str, payload: str) -> bool:
            with lock:
                published_codes.add(topic.split("/")[1])
                if len(published_codes) == len(simulations):
                    stop_event.set()
            return True

    workers = start_vehicle_workers(
        simulations,
        FakePublisher(),  # type: ignore[arg-type]
        stop_event,
        publish_interval_seconds=0.1,
        minimum_speed_kmh=15,
        maximum_speed_kmh=45,
    )
    for worker in workers:
        worker.join(timeout=2)

    assert len(workers) == 3
    assert published_codes == {"BUS-001", "BUS-002", "BUS-003"}
    assert all(not worker.is_alive() for worker in workers)


def test_mqtt_connection_failure_is_logged_and_can_stop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stop_event = threading.Event()
    client = Mock()

    def fail_connect(*args: object, **kwargs: object) -> None:
        stop_event.set()
        raise OSError("broker unavailable")

    client.connect_async.side_effect = fail_connect
    monkeypatch.setattr(simulator.mqtt, "Client", lambda **kwargs: client)
    publisher = MQTTPublisher()

    assert publisher.start(stop_event) is False
    client.loop_start.assert_not_called()


def test_publish_failure_is_reported_without_claiming_success(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = Mock()
    client.publish.return_value = SimpleNamespace(rc=1)
    monkeypatch.setattr(simulator.mqtt, "Client", lambda **kwargs: client)
    publisher = MQTTPublisher()
    publisher._connected.set()

    assert publisher.publish("vehicles/BUS-001/gps", "{}") is False
