import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Sequence


EARTH_RADIUS_KM = 6371.0088
METERS_PER_LATITUDE_DEGREE = 111_320.0
MIN_ETA_SPEED_KMH = 2.0


@dataclass(frozen=True)
class RouteProgressMetrics:
    percent: float
    distance_total_km: float
    distance_travelled_km: float
    distance_remaining_km: float
    avg_speed_kmh: float | None
    eta_seconds: int | None
    eta_at: datetime | None
    off_route: bool
    distance_from_route_m: float
    arrived: bool


def _validate_coordinate(latitude: float, longitude: float) -> None:
    if not math.isfinite(latitude) or not math.isfinite(longitude):
        raise ValueError("Coordinates must be finite")
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise ValueError("Coordinates are outside valid latitude/longitude ranges")


def haversine_distance_km(
    latitude_a: float,
    longitude_a: float,
    latitude_b: float,
    longitude_b: float,
) -> float:
    _validate_coordinate(latitude_a, longitude_a)
    _validate_coordinate(latitude_b, longitude_b)
    lat_a, lat_b = math.radians(latitude_a), math.radians(latitude_b)
    delta_lat = lat_b - lat_a
    delta_lng = math.radians(longitude_b - longitude_a)
    haversine = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat_a) * math.cos(lat_b) * math.sin(delta_lng / 2) ** 2
    )
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(min(1.0, haversine)))


def _cumulative_distances(
    route_points: Sequence[tuple[float, float]],
) -> list[float]:
    cumulative = [0.0]
    for start, end in zip(route_points, route_points[1:]):
        cumulative.append(
            cumulative[-1] + haversine_distance_km(*start, *end)
        )
    return cumulative


def _project_onto_segment(
    latitude: float,
    longitude: float,
    start: tuple[float, float],
    end: tuple[float, float],
) -> tuple[float, float]:
    reference_latitude = math.radians((latitude + start[0] + end[0]) / 3)
    longitude_scale = METERS_PER_LATITUDE_DEGREE * math.cos(reference_latitude)
    dx = (end[1] - start[1]) * longitude_scale
    dy = (end[0] - start[0]) * METERS_PER_LATITUDE_DEGREE
    px = (longitude - start[1]) * longitude_scale
    py = (latitude - start[0]) * METERS_PER_LATITUDE_DEGREE
    segment_squared = dx * dx + dy * dy
    projection_t = (
        0.0 if segment_squared == 0 else (px * dx + py * dy) / segment_squared
    )
    projection_t = min(1.0, max(0.0, projection_t))
    distance_m = math.hypot(px - projection_t * dx, py - projection_t * dy)
    return projection_t, distance_m


def calculate_route_progress(
    route_points: Sequence[tuple[float, float]],
    latitude: float,
    longitude: float,
    avg_speed_kmh: float | None,
    off_route_threshold_m: float = 150.0,
    arrival_threshold_km: float = 0.1,
    now: datetime | None = None,
) -> RouteProgressMetrics | None:
    avg_speed_kmh = _validate_progress_inputs(
        route_points,
        latitude,
        longitude,
        avg_speed_kmh,
        off_route_threshold_m,
        arrival_threshold_km,
    )
    if len(route_points) < 2:
        return None
    measurements = _measure_progress(route_points, latitude, longitude)
    return _build_progress_metrics(
        measurements,
        avg_speed_kmh,
        off_route_threshold_m,
        arrival_threshold_km,
        now,
    )


def _build_progress_metrics(
    measurements: tuple[float, float, float, float, float],
    avg_speed_kmh: float | None,
    off_route_threshold_m: float,
    arrival_threshold_km: float,
    now: datetime | None,
) -> RouteProgressMetrics:
    total, travelled, remaining, percent, distance_from_route = measurements
    off_route = distance_from_route > off_route_threshold_m
    arrived = remaining <= arrival_threshold_km
    eta_seconds = _estimate_eta(remaining, avg_speed_kmh, arrived, off_route)
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None or current_time.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    eta_at = (
        current_time.astimezone(timezone.utc) + timedelta(seconds=eta_seconds)
        if eta_seconds is not None
        else None
    )
    return RouteProgressMetrics(
        percent=round(percent, 1),
        distance_total_km=round(total, 2),
        distance_travelled_km=round(travelled, 2),
        distance_remaining_km=round(remaining, 2),
        avg_speed_kmh=round(avg_speed_kmh, 1) if avg_speed_kmh is not None else None,
        eta_seconds=eta_seconds,
        eta_at=eta_at,
        off_route=off_route,
        distance_from_route_m=round(distance_from_route, 1),
        arrived=arrived,
    )


def _validate_progress_inputs(
    route_points: Sequence[tuple[float, float]],
    latitude: float,
    longitude: float,
    avg_speed_kmh: float | None,
    off_route_threshold_m: float,
    arrival_threshold_km: float,
) -> float | None:
    _validate_coordinate(latitude, longitude)
    for route_latitude, route_longitude in route_points:
        _validate_coordinate(route_latitude, route_longitude)
    if not math.isfinite(off_route_threshold_m) or off_route_threshold_m <= 0:
        raise ValueError("off_route_threshold_m must be finite and greater than zero")
    if not math.isfinite(arrival_threshold_km) or arrival_threshold_km <= 0:
        raise ValueError("arrival_threshold_km must be finite and greater than zero")
    if avg_speed_kmh is not None:
        if not math.isfinite(avg_speed_kmh) or avg_speed_kmh < 0:
            raise ValueError("avg_speed_kmh must be finite and non-negative")
        if avg_speed_kmh < MIN_ETA_SPEED_KMH:
            avg_speed_kmh = None
    return avg_speed_kmh


def _measure_progress(
    route_points: Sequence[tuple[float, float]],
    latitude: float,
    longitude: float,
) -> tuple[float, float, float, float, float]:
    cumulative = _cumulative_distances(route_points)
    total_distance = cumulative[-1]
    travelled, distance_from_route = _nearest_route_position(
        route_points, cumulative, latitude, longitude
    )
    travelled = min(total_distance, max(0.0, travelled))
    remaining = max(0.0, total_distance - travelled)
    percent = 0.0 if total_distance == 0 else travelled / total_distance * 100
    percent = min(100.0, max(0.0, percent))
    return total_distance, travelled, remaining, percent, distance_from_route


def _nearest_route_position(
    route_points: Sequence[tuple[float, float]],
    cumulative: Sequence[float],
    latitude: float,
    longitude: float,
) -> tuple[float, float]:
    nearest_distance = math.inf
    nearest_travelled = 0.0
    for index, (start, end) in enumerate(zip(route_points, route_points[1:])):
        projection_t, distance_m = _project_onto_segment(
            latitude, longitude, start, end
        )
        if distance_m < nearest_distance:
            nearest_distance = distance_m
            segment_length = cumulative[index + 1] - cumulative[index]
            nearest_travelled = cumulative[index] + projection_t * segment_length
    return nearest_travelled, nearest_distance


def _estimate_eta(
    remaining_km: float,
    avg_speed_kmh: float | None,
    arrived: bool,
    off_route: bool,
) -> int | None:
    if off_route:
        return None
    if arrived:
        return 0
    if avg_speed_kmh is None:
        return None
    return round(remaining_km / avg_speed_kmh * 3600)
