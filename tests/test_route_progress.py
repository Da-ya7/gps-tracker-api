import math
from datetime import datetime, timezone

import pytest

from app.services.route_progress_service import (
    RouteProgressMetrics,
    calculate_route_progress,
)

ROUTE = ((0.0, 0.0), (0.0, 1.0))
NOW = datetime(2026, 12, 2, 6, 30, tzinfo=timezone.utc)


def calculate(
    latitude: float,
    longitude: float,
    speed: float | None = 30.0,
    route: tuple[tuple[float, float], ...] = ROUTE,
    off_route_threshold_m: float = 150.0,
) -> RouteProgressMetrics | None:
    return calculate_route_progress(
        route,
        latitude,
        longitude,
        speed,
        off_route_threshold_m=off_route_threshold_m,
        now=NOW,
    )


def test_route_start_and_end_progress_and_arrival() -> None:
    start = calculate(0.0, 0.0)
    end = calculate(0.0, 1.0)

    assert start is not None
    assert end is not None
    assert start.percent == 0.0
    assert end.percent == 100.0
    assert end.arrived is True
    assert end.eta_seconds == 0
    assert end.eta_at == NOW


def test_midpoint_progress_is_approximately_halfway() -> None:
    result = calculate(0.0, 0.5)

    assert result is not None
    assert result.percent == pytest.approx(50.0, abs=0.1)


@pytest.mark.parametrize(
    ("longitude", "expected_percent"),
    [(-1.0, 0.0), (2.0, 100.0)],
)
def test_projection_clamps_before_and_after_route(
    longitude: float,
    expected_percent: float,
) -> None:
    result = calculate(0.0, longitude)

    assert result is not None
    assert result.percent == expected_percent


def test_off_route_uses_strictly_greater_than_threshold() -> None:
    at_threshold = calculate(150 / 111_320, 0.5)
    beyond_threshold = calculate(151 / 111_320, 0.5)

    assert at_threshold is not None
    assert beyond_threshold is not None
    assert at_threshold.off_route is False
    assert beyond_threshold.off_route is True
    assert beyond_threshold.eta_seconds is None


def test_unusable_speed_produces_no_eta() -> None:
    result = calculate(0.0, 0.5, speed=1.99)

    assert result is not None
    assert result.avg_speed_kmh is None
    assert result.eta_seconds is None
    assert result.eta_at is None


def test_single_point_route_returns_none() -> None:
    assert calculate(0.0, 0.0, route=((0.0, 0.0),)) is None


def test_zero_length_segment_does_not_divide_by_zero() -> None:
    result = calculate(0.0, 0.0, route=((0.0, 0.0), (0.0, 0.0)))

    assert result is not None
    assert result.percent == 0.0
    assert result.arrived is True


@pytest.mark.parametrize(
    ("route", "latitude", "longitude", "speed"),
    [
        (ROUTE, math.nan, 0.0, 20.0),
        (((0.0, 0.0), (math.inf, 1.0)), 0.0, 0.0, 20.0),
        (ROUTE, 0.0, 0.0, math.inf),
    ],
)
def test_non_finite_inputs_are_rejected(
    route: tuple[tuple[float, float], ...],
    latitude: float,
    longitude: float,
    speed: float,
) -> None:
    with pytest.raises(ValueError):
        calculate_route_progress(route, latitude, longitude, speed, now=NOW)

