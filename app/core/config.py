from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


_PLACEHOLDER_FRAGMENTS = (
    "replace_with",
    "change_me",
    "changeme",
    "example",
    "your_",
    "<",
    ">",
)


def _is_placeholder(value: str) -> bool:
    lowered = value.lower()
    return any(fragment in lowered for fragment in _PLACEHOLDER_FRAGMENTS)


class Settings(BaseSettings):
    app_name: str = "GPS Vehicle Tracking API"
    app_env: Literal["development", "test", "production"] = "development"
    debug: bool = False
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    cors_allowed_origins: str = ""
    database_url: str
    mysql_database: str | None = None
    mysql_user: str | None = None
    mysql_password: SecretStr | None = None
    database_host_override: str | None = None
    database_port_override: int | None = Field(default=None, ge=1, le=65535)
    mqtt_broker_host: str = "localhost"
    mqtt_broker_port: int = Field(default=1883, ge=1, le=65535)
    secret_key: SecretStr = Field(min_length=32)
    algorithm: Literal["HS256"] = "HS256"
    access_token_expire_minutes: int = Field(default=30, ge=1, le=60)
    auth_rate_limit_per_minute: int = Field(default=5, ge=1)
    auth_rate_limit_window_seconds: int = Field(default=60, ge=1)
    seed_demo_password: SecretStr | None = None
    mqtt_username: str | None = None
    mqtt_password: SecretStr | None = None
    mqtt_tls_ca_cert: str | None = None
    gps_ingest_api_key: SecretStr = Field(min_length=32)
    gps_online_threshold_seconds: int = Field(default=60, ge=1)
    route_off_route_threshold_m: float = Field(
        default=150.0,
        gt=0,
        allow_inf_nan=False,
    )
    route_arrival_threshold_km: float = Field(
        default=0.1,
        gt=0,
        allow_inf_nan=False,
    )
    gps_simulator_publish_interval_seconds: float = Field(
        default=2.0,
        gt=0,
        allow_inf_nan=False,
    )
    gps_simulator_min_speed_kmh: float = Field(
        default=15.0,
        ge=0,
        le=99999.99,
        allow_inf_nan=False,
    )
    gps_simulator_max_speed_kmh: float = Field(
        default=45.0,
        ge=0,
        le=99999.99,
        allow_inf_nan=False,
    )
    gps_simulator_vehicles: str | None = None
    gps_simulator_database_retry_seconds: float = Field(
        default=5.0,
        gt=0,
        allow_inf_nan=False,
    )

    @model_validator(mode="after")
    def validate_gps_simulator_speed_range(self) -> "Settings":
        if self.gps_simulator_min_speed_kmh > self.gps_simulator_max_speed_kmh:
            raise ValueError(
                "GPS_SIMULATOR_MIN_SPEED_KMH must not exceed "
                "GPS_SIMULATOR_MAX_SPEED_KMH"
            )
        return self

    @field_validator("cors_allowed_origins")
    @classmethod
    def normalize_cors_origins(cls, value: str) -> str:
        return ",".join(
            origin.strip().rstrip("/")
            for origin in value.split(",")
            if origin.strip()
        )

    @property
    def cors_origins(self) -> list[str]:
        if not self.cors_allowed_origins:
            return []
        return self.cors_allowed_origins.split(",")

    @property
    def api_docs_enabled(self) -> bool:
        return self.app_env != "production"

    @model_validator(mode="after")
    def validate_production_settings(self) -> "Settings":
        if self.app_env != "production":
            return self

        errors: list[str] = []
        jwt_secret = self.secret_key.get_secret_value()
        gps_key = self.gps_ingest_api_key.get_secret_value()
        if (
            _is_placeholder(jwt_secret)
            or len(set(jwt_secret)) < 16
        ):
            errors.append("SECRET_KEY must be a non-placeholder random secret")
        if (
            _is_placeholder(gps_key)
            or len(set(gps_key)) < 16
        ):
            errors.append("GPS_INGEST_API_KEY must be a non-placeholder random key")
        if jwt_secret == gps_key:
            errors.append("SECRET_KEY and GPS_INGEST_API_KEY must be different")
        if self.debug:
            errors.append("DEBUG must be false in production")
        if self.log_level == "DEBUG":
            errors.append("LOG_LEVEL must not be DEBUG in production")

        try:
            database_url = make_url(self.database_url)
        except Exception:
            errors.append("DATABASE_URL must be a valid MySQL URL")
        else:
            if database_url.drivername != "mysql+pymysql":
                errors.append("DATABASE_URL must use mysql+pymysql")
            if (
                not database_url.host
                or database_url.host.lower() in {"localhost", "127.0.0.1", "::1"}
            ):
                errors.append("DATABASE_URL must use a non-local database host")
            if (
                not database_url.username
                or database_url.username.lower() == "root"
                or not database_url.password
                or _is_placeholder(database_url.password)
                or len(database_url.password) < 24
                or len(set(database_url.password)) < 12
            ):
                errors.append(
                    "DATABASE_URL must contain a strong application database account "
                    "and password"
                )
            mysql_password = (
                self.mysql_password.get_secret_value()
                if self.mysql_password is not None
                else ""
            )
            if (
                not self.mysql_database
                or not self.mysql_user
                or database_url.database != self.mysql_database
                or database_url.username != self.mysql_user
                or database_url.password != mysql_password
            ):
                errors.append(
                    "DATABASE_URL must match MYSQL_DATABASE, MYSQL_USER, and "
                    "MYSQL_PASSWORD"
                )

        if not self.mqtt_broker_host or self.mqtt_broker_host.lower() in {
            "localhost",
            "127.0.0.1",
            "::1",
        }:
            errors.append("MQTT_BROKER_HOST must not be a local loopback in production")
        if not self.mqtt_username or _is_placeholder(self.mqtt_username):
            errors.append("MQTT_USERNAME is required in production")
        mqtt_password = (
            self.mqtt_password.get_secret_value()
            if self.mqtt_password is not None
            else ""
        )
        if (
            len(mqtt_password) < 24
            or _is_placeholder(mqtt_password)
            or len(set(mqtt_password)) < 12
        ):
            errors.append("MQTT_PASSWORD must be a non-placeholder strong password")

        if not self.mqtt_tls_ca_cert or not Path(self.mqtt_tls_ca_cert).is_file():
            errors.append("MQTT_TLS_CA_CERT must point to an existing CA certificate")

        origins = self.cors_origins
        if not origins or "*" in origins:
            errors.append("CORS_ALLOWED_ORIGINS must list explicit production origins")
        else:
            for origin in origins:
                parsed_origin = urlsplit(origin)
                if (
                    _is_placeholder(origin)
                    or parsed_origin.scheme != "https"
                    or not parsed_origin.netloc
                    or parsed_origin.path
                    or parsed_origin.query
                    or parsed_origin.fragment
                ):
                    errors.append(
                        "CORS_ALLOWED_ORIGINS must contain HTTPS origins without paths"
                    )
                    break

        if errors:
            raise ValueError("Invalid production configuration: " + "; ".join(errors))
        return self

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        hide_input_in_errors=True,
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
