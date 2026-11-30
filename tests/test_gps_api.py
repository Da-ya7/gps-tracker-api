from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import GPSHistory, VehicleLatestLocation


def valid_request(vehicle_id: str = "BUS-001") -> dict[str, object]:
    return {
        "vehicle_id": vehicle_id,
        "lat": 13.0827,
        "lng": 80.2707,
        "speed": 40.5,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


def test_rest_ingestion_accepts_valid_api_key_and_uses_shared_service(
    client: TestClient,
    session: Session,
    assignment_data: dict[str, dict[str, object]],
) -> None:
    response = client.post(
        "/api/v1/gps",
        json=valid_request(),
        headers={
            "X-API-Key": settings.gps_ingest_api_key.get_secret_value(),
        },
    )

    vehicle_id = assignment_data["vehicles"]["BUS-001"].id
    latest = session.get(VehicleLatestLocation, vehicle_id)
    assert response.status_code == 202
    assert response.json()["status"] == "accepted"
    assert response.json()["history_inserted"] is True
    assert response.json()["latest_location_updated"] is True
    assert session.scalar(select(func.count()).select_from(GPSHistory)) == 1
    assert latest is not None


def test_rest_ingestion_rejects_missing_or_incorrect_api_key(
    client: TestClient,
) -> None:
    missing_key = client.post("/api/v1/gps", json=valid_request())
    incorrect_key = client.post(
        "/api/v1/gps",
        json=valid_request(),
        headers={"X-API-Key": "incorrect-api-key"},
    )

    assert missing_key.status_code == 401
    assert incorrect_key.status_code == 401
    assert settings.gps_ingest_api_key.get_secret_value() not in (
        missing_key.text + incorrect_key.text
    )


def test_rest_ingestion_validates_gps_body(
    client: TestClient,
    assignment_data: dict[str, dict[str, object]],
) -> None:
    body = valid_request()
    body["lat"] = 91

    response = client.post(
        "/api/v1/gps",
        json=body,
        headers={"X-API-Key": settings.gps_ingest_api_key.get_secret_value()},
    )

    assert response.status_code == 422


def test_rest_ingestion_returns_not_found_for_unknown_vehicle(
    client: TestClient,
) -> None:
    response = client.post(
        "/api/v1/gps",
        json=valid_request("BUS-UNKNOWN"),
        headers={"X-API-Key": settings.gps_ingest_api_key.get_secret_value()},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Unknown vehicle code"


def test_rest_duplicate_message_does_not_duplicate_history(
    client: TestClient,
    session: Session,
    assignment_data: dict[str, dict[str, object]],
) -> None:
    body = valid_request()
    headers = {"X-API-Key": settings.gps_ingest_api_key.get_secret_value()}
    first = client.post("/api/v1/gps", json=body, headers=headers)
    duplicate = client.post("/api/v1/gps", json=body, headers=headers)

    assert first.status_code == 202
    assert first.json()["history_inserted"] is True
    assert duplicate.status_code == 202
    assert duplicate.json()["history_inserted"] is False
    assert session.scalar(select(func.count()).select_from(GPSHistory)) == 1
