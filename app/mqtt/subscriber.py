import json
import logging
import threading
from typing import Any

import paho.mqtt.client as mqtt
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.db.session import SessionLocal
from app.schemas.gps import GPSData
from app.services.gps_ingest_service import (
    UnknownVehicleError,
    ingest_gps_data,
)

logger = logging.getLogger(__name__)


def parse_gps_message(topic: str, payload: bytes) -> GPSData:
    topic_parts = topic.split("/")
    if (
        len(topic_parts) != 3
        or topic_parts[0] != "vehicles"
        or topic_parts[2] != "gps"
        or not topic_parts[1]
    ):
        raise ValueError("Invalid GPS MQTT topic")

    decoded_payload = payload.decode("utf-8")
    parsed_payload: Any = json.loads(decoded_payload)
    if not isinstance(parsed_payload, dict):
        raise ValueError("GPS MQTT payload must be a JSON object")

    data = GPSData.model_validate(parsed_payload)
    if data.vehicle_id != topic_parts[1]:
        raise ValueError("Topic vehicle code does not match payload vehicle_id")
    return data


class MQTTGPSSubscriber:
    def __init__(self) -> None:
        self._client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id="gps-tracker-api",
        )
        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        self._client.on_message = self._on_message
        self._client.reconnect_delay_set(min_delay=1, max_delay=60)
        self._state_lock = threading.Lock()
        self._started = False

        username = settings.mqtt_username
        password = (
            settings.mqtt_password.get_secret_value()
            if settings.mqtt_password is not None
            else None
        )
        if username:
            self._client.username_pw_set(username, password or None)

    def start(self) -> None:
        with self._state_lock:
            if self._started:
                return
            self._started = True

        try:
            self._client.connect_async(
                settings.mqtt_broker_host,
                settings.mqtt_broker_port,
                keepalive=60,
            )
            self._client.loop_start()
            logger.info(
                "MQTT subscriber started for broker %s:%s",
                settings.mqtt_broker_host,
                settings.mqtt_broker_port,
            )
        except Exception:
            with self._state_lock:
                self._started = False
            logger.exception("Could not start MQTT subscriber")

    def stop(self) -> None:
        with self._state_lock:
            if not self._started:
                return
            self._started = False

        try:
            self._client.disconnect()
        except Exception:
            logger.exception("Error disconnecting the MQTT subscriber")
        finally:
            self._client.loop_stop()
            logger.info("MQTT subscriber stopped")

    @staticmethod
    def _on_connect(
        client: mqtt.Client,
        userdata: object,
        flags: object,
        reason_code: object,
        properties: object | None,
    ) -> None:
        if reason_code != 0:
            logger.warning("MQTT connection was rejected: %s", reason_code)
            return

        result, _message_id = client.subscribe("vehicles/+/gps", qos=1)
        if result != mqtt.MQTT_ERR_SUCCESS:
            logger.error("Could not subscribe to GPS topics: result=%s", result)
            return
        logger.info("Subscribed to MQTT topic vehicles/+/gps")

    @staticmethod
    def _on_disconnect(
        client: mqtt.Client,
        userdata: object,
        disconnect_flags: object,
        reason_code: object,
        properties: object | None,
    ) -> None:
        if reason_code != 0:
            logger.warning(
                "MQTT connection lost (%s); Paho will attempt to reconnect",
                reason_code,
            )

    @staticmethod
    def _on_message(
        client: mqtt.Client,
        userdata: object,
        message: mqtt.MQTTMessage,
    ) -> None:
        try:
            data = parse_gps_message(message.topic, message.payload)
            with SessionLocal() as session:
                result = ingest_gps_data(session, data)
            logger.debug(
                "Processed GPS message for %s (history_inserted=%s, latest_updated=%s)",
                result.vehicle_id,
                result.history_inserted,
                result.latest_location_updated,
            )
        except (
            UnicodeDecodeError,
            json.JSONDecodeError,
            ValidationError,
            ValueError,
        ) as error:
            logger.warning("Rejected malformed GPS MQTT message: %s", error)
        except UnknownVehicleError as error:
            logger.warning("Rejected GPS MQTT message for unknown vehicle: %s", error)
        except SQLAlchemyError:
            logger.exception("Database error while processing GPS MQTT message")
        except Exception:
            logger.exception("Unexpected error while processing GPS MQTT message")
