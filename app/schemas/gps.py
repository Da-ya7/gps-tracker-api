from datetime import datetime, timedelta, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MAX_FUTURE_TIMESTAMP_SECONDS = 300


class GPSData(BaseModel):
    vehicle_id: str = Field(min_length=1, max_length=50)
    lat: float = Field(ge=-90, le=90, allow_inf_nan=False)
    lng: float = Field(ge=-180, le=180, allow_inf_nan=False)
    speed: float = Field(ge=0, le=99999.99, allow_inf_nan=False)
    timestamp: datetime

    model_config = ConfigDict(
        extra="forbid",
        revalidate_instances="always",
    )

    @field_validator("vehicle_id")
    @classmethod
    def strip_vehicle_code(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("vehicle_id must not be empty")
        return normalized

    @model_validator(mode="after")
    def normalize_coordinates_and_timestamp(self) -> "GPSData":
        self.lat = round(self.lat, 6)
        self.lng = round(self.lng, 6)
        self.speed = round(self.speed, 2)

        if not -90 <= self.lat <= 90:
            raise ValueError("lat must be between -90 and 90")
        if not -180 <= self.lng <= 180:
            raise ValueError("lng must be between -180 and 180")
        if self.speed < 0:
            raise ValueError("speed must not be negative")

        if self.timestamp.tzinfo is None or self.timestamp.utcoffset() is None:
            raise ValueError("timestamp must include a timezone")

        timestamp_utc = self.timestamp.astimezone(timezone.utc)
        latest_allowed = datetime.now(timezone.utc) + timedelta(
            seconds=MAX_FUTURE_TIMESTAMP_SECONDS
        )
        if timestamp_utc > latest_allowed:
            raise ValueError("timestamp is too far in the future")

        self.timestamp = timestamp_utc.replace(
            microsecond=(timestamp_utc.microsecond // 1000) * 1000
        )
        return self


class GPSIngestionResponse(BaseModel):
    status: Literal["accepted"] = "accepted"
    vehicle_id: str
    history_inserted: bool
    latest_location_updated: bool


class RouteProgress(BaseModel):
    percent: float = Field(ge=0, le=100, allow_inf_nan=False)
    distance_total_km: float = Field(ge=0, allow_inf_nan=False)
    distance_travelled_km: float = Field(ge=0, allow_inf_nan=False)
    distance_remaining_km: float = Field(ge=0, allow_inf_nan=False)
    avg_speed_kmh: float | None = Field(default=None, allow_inf_nan=False)
    eta_seconds: int | None = Field(default=None, ge=0)
    eta_at: datetime | None
    off_route: bool
    distance_from_route_m: float = Field(ge=0, allow_inf_nan=False)
    arrived: bool

    @field_validator("percent", "avg_speed_kmh", "distance_from_route_m")
    @classmethod
    def round_one_decimal(cls, value: float | None) -> float | None:
        return round(value, 1) if value is not None else None

    @field_validator(
        "distance_total_km",
        "distance_travelled_km",
        "distance_remaining_km",
    )
    @classmethod
    def round_two_decimals(cls, value: float) -> float:
        return round(value, 2)


class VehicleLocationResponse(BaseModel):
    vehicle_id: str
    latitude: float | None
    longitude: float | None
    speed: float | None
    timestamp: datetime | None
    status: Literal["online", "offline"]
    route_progress: RouteProgress | None = None


class GPSHistoryItem(BaseModel):
    latitude: float = Field(validation_alias="lat")
    longitude: float = Field(validation_alias="lng")
    speed: float
    timestamp: datetime = Field(validation_alias="ts")

    model_config = ConfigDict(from_attributes=True)

    @field_validator("timestamp")
    @classmethod
    def serialize_timestamp_as_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class GPSHistoryResponse(BaseModel):
    items: list[GPSHistoryItem]
    limit: int
    offset: int
