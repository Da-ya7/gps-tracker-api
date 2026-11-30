from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "GPS Vehicle Tracking API"
    app_env: str = "development"
    database_url: str
    database_host_override: str | None = None
    database_port_override: int | None = Field(default=None, ge=1, le=65535)
    mqtt_broker_host: str = "localhost"
    mqtt_broker_port: int = Field(default=1883, ge=1, le=65535)
    secret_key: SecretStr = Field(min_length=32)
    algorithm: Literal["HS256"] = "HS256"
    access_token_expire_minutes: int = Field(default=60, ge=1)
    seed_demo_password: SecretStr | None = None
    mqtt_username: str | None = None
    mqtt_password: SecretStr | None = None
    gps_ingest_api_key: SecretStr = Field(min_length=32)
    gps_online_threshold_seconds: int = Field(default=60, ge=1)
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

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
