import json
import logging
import math
import signal
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from random import Random
from uuid import uuid4

import paho.mqtt.client as mqtt
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, joinedload, selectinload, sessionmaker

from app.core.config import settings
from app.db.session import SessionLocal, engine
from app.models import Assignment, Route, Vehicle
from app.schemas.gps import GPSData

logger = logging.getLogger(__name__)
EARTH_RADIUS_KM = 6371.0088
DISTANCE_EPSILON_KM = 1e-12


@dataclass(frozen=True)
class Coordinate:
    latitude: float
    longitude: float

    def __post_init__(self) -> None:
        if (
            not math.isfinite(self.latitude)
            or not math.isfinite(self.longitude)
            or not -90 <= self.latitude <= 90
            or not -180 <= self.longitude <= 180
        ):
            raise ValueError("Route coordinate is outside valid GPS bounds")


def haversine_distance_km(start: Coordinate, end: Coordinate) -> float:
    latitude_delta = math.radians(end.latitude - start.latitude)
    longitude_delta = math.radians(end.longitude - start.longitude)
    start_latitude = math.radians(start.latitude)
    end_latitude = math.radians(end.latitude)

    haversine = (
        math.sin(latitude_delta / 2) ** 2
        + math.cos(start_latitude)
        * math.cos(end_latitude)
        * math.sin(longitude_delta / 2) ** 2
    )
    central_angle = 2 * math.atan2(
        math.sqrt(haversine),
        math.sqrt(max(0.0, 1 - haversine)),
    )
    return EARTH_RADIUS_KM * central_angle


def distance_for_speed_km(speed_kmh: float, elapsed_seconds: float) -> float:
    if (
        not math.isfinite(speed_kmh)
        or not math.isfinite(elapsed_seconds)
        or speed_kmh < 0
        or elapsed_seconds < 0
    ):
        raise ValueError("Speed and elapsed time must be finite and non-negative")
    return speed_kmh * elapsed_seconds / 3600


@dataclass
class RouteMotion:
    points: tuple[Coordinate, ...]
    segment_index: int = field(default=0, init=False)
    segment_progress: float = field(default=0.0, init=False)
    _segment_lengths_km: tuple[float, ...] = field(default=(), init=False, repr=False)
    _total_distance_km: float = field(default=0.0, init=False, repr=False)

    def __post_init__(self) -> None:
        if len(self.points) < 2:
            raise ValueError("A simulated route needs at least two route points")

        self._segment_lengths_km = tuple(
            haversine_distance_km(point, self.points[(index + 1) % len(self.points)])
            for index, point in enumerate(self.points)
        )
        self._total_distance_km = sum(self._segment_lengths_km)
        if self._total_distance_km <= DISTANCE_EPSILON_KM:
            raise ValueError("A simulated route must have non-zero length")

    @property
    def position(self) -> Coordinate:
        start = self.points[self.segment_index]
        end = self.points[(self.segment_index + 1) % len(self.points)]
        return Coordinate(
            latitude=start.latitude
            + (end.latitude - start.latitude) * self.segment_progress,
            longitude=start.longitude
            + (end.longitude - start.longitude) * self.segment_progress,
        )

    def advance(self, distance_km: float) -> Coordinate:
        if not math.isfinite(distance_km) or distance_km < 0:
            raise ValueError("Distance must be finite and non-negative")
        distance_left = distance_km % self._total_distance_km

        while distance_left > DISTANCE_EPSILON_KM:
            segment_length = self._segment_lengths_km[self.segment_index]
            if segment_length <= DISTANCE_EPSILON_KM:
                self._move_to_next_segment()
                continue

            segment_remaining = segment_length * (1 - self.segment_progress)
            if distance_left >= segment_remaining - DISTANCE_EPSILON_KM:
                distance_left = max(0.0, distance_left - segment_remaining)
                self._move_to_next_segment()
            else:
                self.segment_progress += distance_left / segment_length
                distance_left = 0.0

        return self.position

    def _move_to_next_segment(self) -> None:
        self.segment_index = (self.segment_index + 1) % len(self.points)
        self.segment_progress = 0.0


@dataclass
class VehicleSimulation:
    vehicle_code: str
    route_points: tuple[Coordinate, ...]
    motion: RouteMotion = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self.motion = RouteMotion(self.route_points)


def build_gps_message(
    vehicle_code: str,
    position: Coordinate,
    speed_kmh: float,
    timestamp: datetime,
) -> tuple[str, str]:
    gps_data = GPSData(
        vehicle_id=vehicle_code,
        lat=position.latitude,
        lng=position.longitude,
        speed=speed_kmh,
        timestamp=timestamp,
    )
    topic = f"vehicles/{gps_data.vehicle_id}/gps"
    payload = json.dumps(
        gps_data.model_dump(mode="json"),
        separators=(",", ":"),
    )
    return topic, payload


def parse_vehicle_selection(value: str | None) -> set[str] | None:
    if not value:
        return None
    codes = {code.strip() for code in value.split(",") if code.strip()}
    return codes or None


def load_vehicle_routes(
    session: Session,
    selected_codes: set[str] | None = None,
) -> list[VehicleSimulation]:
    statement = select(Assignment).options(
        joinedload(Assignment.vehicle),
        selectinload(Assignment.route).selectinload(Route.route_points),
    )
    if selected_codes:
        statement = (
            statement.join(Assignment.vehicle)
            .where(Vehicle.code.in_(selected_codes))
        )

    assignments = session.scalars(statement).unique().all()
    simulations: list[VehicleSimulation] = []
    found_codes: set[str] = set()

    for assignment in assignments:
        vehicle_code = assignment.vehicle.code
        found_codes.add(vehicle_code)
        if (
            vehicle_code != vehicle_code.strip()
            or any(character in vehicle_code for character in "/+#")
        ):
            logger.warning(
                "Skipping vehicle %s because its code cannot be used in a GPS MQTT topic",
                vehicle_code,
            )
            continue

        route_points = sorted(
            assignment.route.route_points,
            key=lambda route_point: route_point.seq,
        )
        if len(route_points) < 2:
            logger.warning(
                "Skipping vehicle %s: assigned route %s has fewer than two route points",
                vehicle_code,
                assignment.route.name,
            )
            continue

        try:
            coordinates = tuple(
                Coordinate(float(point.lat), float(point.lng))
                for point in route_points
            )
            simulation = VehicleSimulation(vehicle_code, coordinates)
        except ValueError as error:
            logger.warning(
                "Skipping vehicle %s: invalid assigned route %s: %s",
                vehicle_code,
                assignment.route.name,
                error,
            )
            continue

        simulations.append(simulation)
        logger.info(
            "Loaded %d route points for vehicle %s on route %s",
            len(coordinates),
            vehicle_code,
            assignment.route.name,
        )

    if selected_codes:
        for missing_code in sorted(selected_codes - found_codes):
            logger.warning(
                "Selected vehicle %s has no database assignment",
                missing_code,
            )
    return simulations


def load_vehicle_routes_with_retry(
    session_factory: sessionmaker[Session],
    selected_codes: set[str] | None,
    stop_event: threading.Event,
    retry_seconds: float,
) -> list[VehicleSimulation]:
    delay = retry_seconds
    while not stop_event.is_set():
        try:
            with session_factory() as session:
                return load_vehicle_routes(session, selected_codes)
        except SQLAlchemyError:
            logger.exception(
                "Could not load vehicle routes from MySQL; retrying in %.1f seconds",
                delay,
            )
            if stop_event.wait(delay):
                return []
            delay = min(delay * 2, 30.0)
    return []


class MQTTPublisher:
    def __init__(
        self,
        client: mqtt.Client | None = None,
        publish_timeout_seconds: float = 5.0,
    ) -> None:
        self._client = client or mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=f"gps-sim-{uuid4().hex[:12]}",
        )
        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        self._client.on_connect_fail = self._on_connect_fail
        self._client.reconnect_delay_set(min_delay=1, max_delay=30)
        self._connected = threading.Event()
        self._loop_started = False
        self._publish_timeout_seconds = publish_timeout_seconds

        username = settings.mqtt_username
        password = (
            settings.mqtt_password.get_secret_value()
            if settings.mqtt_password is not None
            else None
        )
        if username:
            self._client.username_pw_set(username, password or None)
        if settings.mqtt_tls_ca_cert:
            self._client.tls_set(ca_certs=settings.mqtt_tls_ca_cert)

    def start(self, stop_event: threading.Event) -> bool:
        while not stop_event.is_set():
            try:
                self._client.connect_async(
                    settings.mqtt_broker_host,
                    settings.mqtt_broker_port,
                    keepalive=60,
                )
                self._client.loop_start()
                self._loop_started = True
                break
            except Exception:
                logger.exception("Could not start the MQTT publisher")
                if stop_event.wait(5):
                    return False

        next_wait_log = time.monotonic() + 10
        while not stop_event.is_set():
            if self._connected.wait(timeout=0.5):
                logger.info(
                    "Connected GPS simulator to MQTT broker %s:%s",
                    settings.mqtt_broker_host,
                    settings.mqtt_broker_port,
                )
                return True
            if time.monotonic() >= next_wait_log:
                logger.info("Waiting for the MQTT broker connection")
                next_wait_log = time.monotonic() + 10
        return False

    def publish(self, topic: str, payload: str) -> bool:
        if not self._connected.is_set():
            logger.warning("Cannot publish %s: MQTT broker is disconnected", topic)
            return False

        try:
            message_info = self._client.publish(topic, payload, qos=1)
            if message_info.rc != mqtt.MQTT_ERR_SUCCESS:
                logger.error(
                    "MQTT publish failed for %s: result=%s",
                    topic,
                    message_info.rc,
                )
                return False

            message_info.wait_for_publish(timeout=self._publish_timeout_seconds)
            if not message_info.is_published():
                logger.error("MQTT publish timed out for %s", topic)
                return False
            return True
        except Exception:
            logger.exception("MQTT publish failed for %s", topic)
            return False

    def stop(self) -> None:
        if not self._loop_started:
            return
        try:
            self._client.disconnect()
        except Exception:
            logger.exception("Error disconnecting the GPS simulator from MQTT")
        finally:
            try:
                self._client.loop_stop()
            except Exception:
                logger.exception("Error stopping the GPS simulator MQTT loop")
            self._loop_started = False
            self._connected.clear()
            logger.info("GPS simulator MQTT publisher stopped")

    def _on_connect(
        self,
        client: mqtt.Client,
        userdata: object,
        flags: object,
        reason_code: object,
        properties: object | None,
    ) -> None:
        if reason_code != 0:
            logger.warning("MQTT broker rejected the simulator: %s", reason_code)
            return
        self._connected.set()
        logger.info("MQTT publisher connected")

    def _on_disconnect(
        self,
        client: mqtt.Client,
        userdata: object,
        disconnect_flags: object,
        reason_code: object,
        properties: object | None,
    ) -> None:
        self._connected.clear()
        if reason_code != 0:
            logger.warning(
                "MQTT publisher disconnected (%s); Paho will attempt to reconnect",
                reason_code,
            )
        else:
            logger.info("MQTT publisher disconnected")

    @staticmethod
    def _on_connect_fail(client: mqtt.Client, userdata: object) -> None:
        logger.warning("Could not connect to the MQTT broker; Paho will retry")


def simulate_vehicle(
    simulation: VehicleSimulation,
    publisher: MQTTPublisher,
    stop_event: threading.Event,
    publish_interval_seconds: float,
    minimum_speed_kmh: float,
    maximum_speed_kmh: float,
    random_source: Random | None = None,
) -> None:
    if publish_interval_seconds <= 0 or minimum_speed_kmh > maximum_speed_kmh:
        raise ValueError("Invalid GPS simulator interval or speed range")

    random_source = random_source or Random()
    last_update = time.monotonic()
    next_publish = last_update

    while not stop_event.is_set():
        now = time.monotonic()
        speed_kmh = random_source.uniform(minimum_speed_kmh, maximum_speed_kmh)
        distance_km = distance_for_speed_km(speed_kmh, now - last_update)
        position = simulation.motion.advance(distance_km)
        timestamp = datetime.now(timezone.utc)
        topic, payload = build_gps_message(
            simulation.vehicle_code,
            position,
            speed_kmh,
            timestamp,
        )

        if publisher.publish(topic, payload):
            logger.debug(
                "Published GPS update for vehicle %s (%.2f km/h)",
                simulation.vehicle_code,
                speed_kmh,
            )

        last_update = now
        next_publish += publish_interval_seconds
        current_time = time.monotonic()
        if next_publish <= current_time:
            next_publish = current_time + publish_interval_seconds
        stop_event.wait(max(0.0, next_publish - time.monotonic()))


def _run_vehicle_safely(
    simulation: VehicleSimulation,
    publisher: MQTTPublisher,
    stop_event: threading.Event,
    publish_interval_seconds: float,
    minimum_speed_kmh: float,
    maximum_speed_kmh: float,
) -> None:
    try:
        simulate_vehicle(
            simulation,
            publisher,
            stop_event,
            publish_interval_seconds,
            minimum_speed_kmh,
            maximum_speed_kmh,
        )
    except Exception:
        logger.exception(
            "GPS simulation stopped unexpectedly for vehicle %s",
            simulation.vehicle_code,
        )


def start_vehicle_workers(
    simulations: list[VehicleSimulation],
    publisher: MQTTPublisher,
    stop_event: threading.Event,
    publish_interval_seconds: float,
    minimum_speed_kmh: float,
    maximum_speed_kmh: float,
) -> list[threading.Thread]:
    workers = [
        threading.Thread(
            target=_run_vehicle_safely,
            args=(
                simulation,
                publisher,
                stop_event,
                publish_interval_seconds,
                minimum_speed_kmh,
                maximum_speed_kmh,
            ),
            name=f"gps-sim-{simulation.vehicle_code}",
        )
        for simulation in simulations
    ]
    for worker in workers:
        worker.start()
    return workers


def _install_termination_handler(stop_event: threading.Event) -> None:
    def handle_termination(signum: int, _frame: object) -> None:
        logger.info("Received shutdown signal %s; stopping GPS simulator", signum)
        stop_event.set()

    signal.signal(signal.SIGTERM, handle_termination)


def main() -> int:
    logging.basicConfig(
        level=getattr(logging, settings.log_level),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    stop_event = threading.Event()
    _install_termination_handler(stop_event)
    publisher: MQTTPublisher | None = None
    workers: list[threading.Thread] = []

    logger.info(
        "Starting GPS simulator: interval=%.2fs, speed=%.1f-%.1f km/h",
        settings.gps_simulator_publish_interval_seconds,
        settings.gps_simulator_min_speed_kmh,
        settings.gps_simulator_max_speed_kmh,
    )
    try:
        simulations = load_vehicle_routes_with_retry(
            SessionLocal,
            parse_vehicle_selection(settings.gps_simulator_vehicles),
            stop_event,
            settings.gps_simulator_database_retry_seconds,
        )
        if stop_event.is_set():
            return 0
        if not simulations:
            logger.warning("No vehicles with valid assigned routes were found")
            return 0

        publisher = MQTTPublisher()
        if not publisher.start(stop_event):
            return 0

        workers = start_vehicle_workers(
            simulations,
            publisher,
            stop_event,
            settings.gps_simulator_publish_interval_seconds,
            settings.gps_simulator_min_speed_kmh,
            settings.gps_simulator_max_speed_kmh,
        )
        logger.info("Simulating %d assigned vehicles", len(workers))
        while any(worker.is_alive() for worker in workers):
            time.sleep(0.5)
        if not stop_event.is_set():
            logger.error("All GPS simulator vehicle workers stopped unexpectedly")
            return 1
        return 0
    except KeyboardInterrupt:
        logger.info("GPS simulator interrupted; shutting down")
        return 0
    finally:
        stop_event.set()
        for worker in workers:
            worker.join()
        if publisher is not None:
            publisher.stop()
        engine.dispose()
        logger.info("GPS simulator shut down")


if __name__ == "__main__":
    raise SystemExit(main())
