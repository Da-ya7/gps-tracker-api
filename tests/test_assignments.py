import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import create_access_token
from app.models import User

ASSIGNED_USERS = (
    ("user1", "A", "BUS-001"),
    ("user2", "B", "BUS-002"),
    ("user3", "A", "BUS-003"),
)


def bearer_headers(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


@pytest.mark.parametrize("user_key,route_key,vehicle_code", ASSIGNED_USERS)
def test_user_receives_only_assigned_route(
    client: TestClient,
    assignment_data: dict[str, dict[str, object]],
    user_key: str,
    route_key: str,
    vehicle_code: str,
) -> None:
    user = assignment_data["users"][user_key]
    expected_route = assignment_data["routes"][route_key]

    response = client.get("/api/v1/me/route", headers=bearer_headers(user))

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == expected_route.id
    assert body["name"] == expected_route.name
    assert [point["seq"] for point in body["points"]] == sorted(
        point["seq"] for point in body["points"]
    )
    if route_key == "A":
        assert body["points"][0] == {
            "seq": 1,
            "lat": 13.0827,
            "lng": 80.2707,
        }


@pytest.mark.parametrize("user_key,route_key,vehicle_code", ASSIGNED_USERS)
def test_user_receives_only_assigned_vehicle(
    client: TestClient,
    assignment_data: dict[str, dict[str, object]],
    user_key: str,
    route_key: str,
    vehicle_code: str,
) -> None:
    user = assignment_data["users"][user_key]

    response = client.get("/api/v1/me/vehicle", headers=bearer_headers(user))

    assert response.status_code == 200
    assert response.json()["code"] == vehicle_code
    assert "mqtt_id" not in response.json()


@pytest.mark.parametrize(
    "user_key,other_vehicle_code",
    [("user1", "BUS-002"), ("user2", "BUS-001")],
)
def test_user_cannot_fetch_another_users_vehicle(
    client: TestClient,
    assignment_data: dict[str, dict[str, object]],
    user_key: str,
    other_vehicle_code: str,
) -> None:
    user = assignment_data["users"][user_key]
    other_vehicle = assignment_data["vehicles"][other_vehicle_code]

    response = client.get(
        f"/api/v1/vehicles/{other_vehicle.id}",
        headers=bearer_headers(user),
    )

    assert response.status_code == 403


def test_user_can_fetch_their_own_vehicle_by_id(
    client: TestClient,
    assignment_data: dict[str, dict[str, object]],
) -> None:
    user = assignment_data["users"]["user1"]
    vehicle = assignment_data["vehicles"]["BUS-001"]

    response = client.get(
        f"/api/v1/vehicles/{vehicle.id}",
        headers=bearer_headers(user),
    )

    assert response.status_code == 200
    assert response.json() == {
        "id": vehicle.id,
        "code": "BUS-001",
        "plate": "TEST-001",
    }


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/me/route",
        "/api/v1/me/vehicle",
        "/api/v1/vehicles/1",
    ],
)
@pytest.mark.parametrize(
    "headers",
    [{}, {"Authorization": "Bearer invalid.token.value"}],
    ids=["missing-token", "invalid-token"],
)
def test_assignment_endpoints_require_valid_authentication(
    client: TestClient,
    path: str,
    headers: dict[str, str],
) -> None:
    response = client.get(path, headers=headers)

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_me_endpoints_ignore_tampered_resource_and_user_ids(
    client: TestClient,
    assignment_data: dict[str, dict[str, object]],
) -> None:
    user = assignment_data["users"]["user1"]
    another_user = assignment_data["users"]["user2"]
    another_route = assignment_data["routes"]["B"]
    another_vehicle = assignment_data["vehicles"]["BUS-002"]
    headers = bearer_headers(user)

    route_response = client.get(
        "/api/v1/me/route",
        params={"route_id": another_route.id, "user_id": another_user.id},
        headers=headers,
    )
    vehicle_response = client.get(
        "/api/v1/me/vehicle",
        params={"vehicle_id": another_vehicle.id, "user_id": another_user.id},
        headers=headers,
    )

    assert route_response.status_code == 200
    assert route_response.json()["name"] == "Route A"
    assert vehicle_response.status_code == 200
    assert vehicle_response.json()["code"] == "BUS-001"


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/me/route",
        "/api/v1/me/vehicle",
        "/api/v1/me/vehicle/location",
        "/api/v1/me/vehicle/history",
    ],
)
def test_user_without_assignment_receives_not_found(
    client: TestClient,
    session: Session,
    path: str,
) -> None:
    user = User(
        email="unassigned@example.com",
        password_hash="unused-test-hash",
        name="Unassigned User",
    )
    session.add(user)
    session.commit()

    response = client.get(path, headers=bearer_headers(user))

    assert response.status_code == 404
    assert response.json()["detail"] == "No assignment found for the current user"


def test_vehicle_id_endpoint_returns_not_found_for_unknown_vehicle(
    client: TestClient,
    assignment_data: dict[str, dict[str, object]],
) -> None:
    user = assignment_data["users"]["user1"]

    response = client.get("/api/v1/vehicles/999999", headers=bearer_headers(user))

    assert response.status_code == 404
    assert response.json()["detail"] == "Vehicle not found"


def test_swagger_lists_protected_assignment_routes(
    client: TestClient,
) -> None:
    schema = client.get("/openapi.json").json()

    for path in (
        "/api/v1/me/route",
        "/api/v1/me/vehicle",
        "/api/v1/vehicles/{vehicle_id}",
    ):
        operation = schema["paths"][path]["get"]
        assert operation["security"]
