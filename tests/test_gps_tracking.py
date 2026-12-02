from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import create_access_token
from app.models import User
from app.schemas.gps import GPSData
from app.services.gps_ingest_service import ingest_gps_data


def headers_for(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


def record_gps(
    session: Session,
    vehicle_id: str,
    timestamp: datetime,
    latitude: float,
    speed: float = 40.5,
) -> None:
    ingest_gps_data(
        session,
        GPSData(
            vehicle_id=vehicle_id,
            lat=latitude,
            lng=80.2707,
            speed=speed,
            timestamp=timestamp,
        ),
    )


def test_current_location_returns_offline_when_no_record_exists(
    client: TestClient,
    assignment_data: dict[str, dict[str, object]],
) -> None:
    user = assignment_data["users"]["user1"]

    response = client.get(
        "/api/v1/me/vehicle/location",
        headers=headers_for(user),
    )

    assert response.status_code == 200
    assert response.json() == {
        "vehicle_id": "BUS-001",
        "latitude": None,
        "longitude": None,
        "speed": None,
        "timestamp": None,
        "status": "offline",
        "route_progress": None,
    }


def test_current_location_is_online_for_recent_update(
    client: TestClient,
    session: Session,
    assignment_data: dict[str, dict[str, object]],
) -> None:
    user = assignment_data["users"]["user1"]
    record_gps(
        session,
        "BUS-001",
        datetime.now(timezone.utc) - timedelta(seconds=30),
        13.0827,
    )

    response = client.get(
        "/api/v1/me/vehicle/location",
        headers=headers_for(user),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "online"
    assert body["latitude"] == 13.0827
    assert body["longitude"] == 80.2707
    assert body["speed"] == 40.5
    assert body["timestamp"] is not None
    assert body["vehicle_id"] == "BUS-001"
    assert body["route_progress"]["percent"] == 0.0
    assert body["route_progress"]["off_route"] is False
    assert body["route_progress"]["avg_speed_kmh"] == 40.5
    assert body["route_progress"]["eta_at"].endswith("Z")


def test_current_location_is_offline_for_old_update(
    client: TestClient,
    session: Session,
    assignment_data: dict[str, dict[str, object]],
) -> None:
    user = assignment_data["users"]["user1"]
    record_gps(
        session,
        "BUS-001",
        datetime.now(timezone.utc)
        - timedelta(seconds=settings.gps_online_threshold_seconds + 5),
        13.0827,
    )

    response = client.get(
        "/api/v1/me/vehicle/location",
        headers=headers_for(user),
    )

    assert response.status_code == 200
    assert response.json()["status"] == "offline"
    assert response.json()["route_progress"] is None


def test_route_progress_uses_only_the_current_users_assigned_route(
    client: TestClient,
    session: Session,
    assignment_data: dict[str, dict[str, object]],
) -> None:
    now = datetime.now(timezone.utc)
    record_gps(session, "BUS-001", now, 13.0827)
    record_gps(session, "BUS-002", now, 13.0827)

    user1_response = client.get(
        "/api/v1/me/vehicle/location",
        headers=headers_for(assignment_data["users"]["user1"]),
    )
    user2_response = client.get(
        "/api/v1/me/vehicle/location",
        headers=headers_for(assignment_data["users"]["user2"]),
    )

    assert user1_response.status_code == user2_response.status_code == 200
    assert user1_response.json()["vehicle_id"] == "BUS-001"
    assert user1_response.json()["route_progress"]["off_route"] is False
    assert user2_response.json()["vehicle_id"] == "BUS-002"
    assert user2_response.json()["route_progress"]["off_route"] is True


def test_route_progress_averages_only_latest_ten_recent_usable_speeds(
    client: TestClient,
    session: Session,
    assignment_data: dict[str, dict[str, object]],
) -> None:
    user = assignment_data["users"]["user1"]
    now = datetime.now(timezone.utc)
    record_gps(session, "BUS-001", now - timedelta(minutes=4), 13.08, 100.0)
    for sample in range(10):
        record_gps(
            session,
            "BUS-001",
            now - timedelta(minutes=3, seconds=40 - sample * 20),
            13.08,
            20.0,
        )

    response = client.get(
        "/api/v1/me/vehicle/location",
        headers=headers_for(user),
    )

    assert response.status_code == 200
    assert response.json()["route_progress"]["avg_speed_kmh"] == 20.0


def test_current_location_never_uses_another_users_vehicle_id(
    client: TestClient,
    session: Session,
    assignment_data: dict[str, dict[str, object]],
) -> None:
    user1 = assignment_data["users"]["user1"]
    record_gps(session, "BUS-001", datetime.now(timezone.utc), 13.0827)
    record_gps(session, "BUS-002", datetime.now(timezone.utc), 12.5)

    response = client.get(
        "/api/v1/me/vehicle/location",
        params={"vehicle_id": assignment_data["vehicles"]["BUS-002"].id},
        headers=headers_for(user1),
    )

    assert response.status_code == 200
    assert response.json()["vehicle_id"] == "BUS-001"
    assert response.json()["latitude"] == 13.0827


def test_history_returns_only_assigned_vehicle_in_timestamp_order(
    client: TestClient,
    session: Session,
    assignment_data: dict[str, dict[str, object]],
) -> None:
    user1 = assignment_data["users"]["user1"]
    now = datetime.now(timezone.utc)
    for minutes_ago, latitude in ((3, 13.1), (2, 13.2), (1, 13.3)):
        record_gps(
            session,
            "BUS-001",
            now - timedelta(minutes=minutes_ago),
            latitude,
        )
    record_gps(session, "BUS-002", now, 12.5)

    response = client.get(
        "/api/v1/me/vehicle/history",
        params={
            "vehicle_id": assignment_data["vehicles"]["BUS-002"].id,
            "limit": 10,
        },
        headers=headers_for(user1),
    )

    assert response.status_code == 200
    body = response.json()
    assert [item["latitude"] for item in body["items"]] == [13.1, 13.2, 13.3]
    assert [item["timestamp"] for item in body["items"]] == sorted(
        item["timestamp"] for item in body["items"]
    )
    assert body["limit"] == 10
    assert body["offset"] == 0


def test_history_date_filters_and_pagination(
    client: TestClient,
    session: Session,
    assignment_data: dict[str, dict[str, object]],
) -> None:
    user = assignment_data["users"]["user1"]
    now = datetime.now(timezone.utc)
    for minutes_ago, latitude in ((3, 13.1), (2, 13.2), (1, 13.3)):
        record_gps(
            session,
            "BUS-001",
            now - timedelta(minutes=minutes_ago),
            latitude,
        )

    response = client.get(
        "/api/v1/me/vehicle/history",
        params={
            "from": (now - timedelta(minutes=2, seconds=30)).isoformat(),
            "to": (now - timedelta(minutes=1, seconds=30)).isoformat(),
            "limit": 2,
            "offset": 0,
        },
        headers=headers_for(user),
    )

    assert response.status_code == 200
    assert [item["latitude"] for item in response.json()["items"]] == [13.2]

    paginated = client.get(
        "/api/v1/me/vehicle/history",
        params={"limit": 2, "offset": 1},
        headers=headers_for(user),
    )
    assert [item["latitude"] for item in paginated.json()["items"]] == [13.2, 13.3]


def test_history_returns_empty_list_when_no_records_exist(
    client: TestClient,
    assignment_data: dict[str, dict[str, object]],
) -> None:
    user = assignment_data["users"]["user1"]

    response = client.get(
        "/api/v1/me/vehicle/history",
        headers=headers_for(user),
    )

    assert response.status_code == 200
    assert response.json()["items"] == []


def test_history_rejects_reversed_or_naive_date_range(
    client: TestClient,
    assignment_data: dict[str, dict[str, object]],
) -> None:
    user = assignment_data["users"]["user1"]
    headers = headers_for(user)
    now = datetime.now(timezone.utc)

    reversed_range = client.get(
        "/api/v1/me/vehicle/history",
        params={"from": now.isoformat(), "to": (now - timedelta(days=1)).isoformat()},
        headers=headers,
    )
    naive_range = client.get(
        "/api/v1/me/vehicle/history",
        params={"from": "2026-12-01T10:00:00"},
        headers=headers,
    )

    assert reversed_range.status_code == 422
    assert naive_range.status_code == 422


def test_history_rejects_out_of_range_pagination(
    client: TestClient,
    assignment_data: dict[str, dict[str, object]],
) -> None:
    user = assignment_data["users"]["user1"]

    response = client.get(
        "/api/v1/me/vehicle/history",
        params={"limit": 1001},
        headers=headers_for(user),
    )

    assert response.status_code == 422
