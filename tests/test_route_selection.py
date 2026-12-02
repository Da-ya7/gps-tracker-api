from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import create_access_token
from app.models import Assignment, Route, User, Vehicle


def headers_for(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


def create_unassigned_user(session: Session, email: str) -> User:
    user = User(
        email=email,
        password_hash="unused-test-hash",
        name="New User",
    )
    session.add(user)
    session.commit()
    return user


def test_route_catalog_requires_auth_and_exposes_only_picker_fields(
    client: TestClient,
    assignment_data: dict[str, dict[str, object]],
) -> None:
    assert client.get("/api/v1/routes").status_code == 401
    user = assignment_data["users"]["user1"]

    response = client.get("/api/v1/routes", headers=headers_for(user))

    assert response.status_code == 200
    routes = response.json()
    assert [route["name"] for route in routes] == ["Route A", "Route B"]
    assert routes[0]["point_count"] == 3
    assert routes[0]["vehicle_count"] == 2
    assert set(routes[0]) == {
        "id",
        "name",
        "description",
        "start_name",
        "end_name",
        "point_count",
        "vehicle_count",
    }
    assert "lat" not in routes[0]
    assert "user_id" not in routes[0]


def test_route_selection_returns_404_for_unknown_route(
    client: TestClient,
    session: Session,
) -> None:
    user = create_unassigned_user(session, "unknown-route@example.com")

    response = client.post(
        "/api/v1/me/assignment",
        json={"route_id": 999999},
        headers=headers_for(user),
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Route not found"


def test_route_selection_returns_409_when_route_has_no_vehicles(
    client: TestClient,
    session: Session,
) -> None:
    user = create_unassigned_user(session, "empty-route@example.com")
    route = Route(
        name="Empty route",
        description=None,
        start_name="Start",
        end_name="End",
    )
    session.add(route)
    session.commit()

    response = client.post(
        "/api/v1/me/assignment",
        json={"route_id": route.id},
        headers=headers_for(user),
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "No vehicle available for this route"


def test_route_selection_chooses_least_loaded_vehicle_then_lowest_id(
    client: TestClient,
    session: Session,
    assignment_data: dict[str, dict[str, object]],
) -> None:
    route_a = assignment_data["routes"]["A"]
    session.add_all(
        [
            User(
                email="extra-bus1-user@example.com",
                password_hash="unused-test-hash",
                name="Extra User",
                assignment=Assignment(
                    route=route_a,
                    vehicle=assignment_data["vehicles"]["BUS-001"],
                ),
            ),
            User(
                email="bus4-user@example.com",
                password_hash="unused-test-hash",
                name="Bus Four User",
                assignment=Assignment(
                    route=route_a,
                    vehicle=Vehicle(
                        code="BUS-004",
                        plate="TEST-004",
                        mqtt_id="test-004",
                        route=route_a,
                    ),
                ),
            ),
        ]
    )
    selecting_user = User(
        email="selecting-user@example.com",
        password_hash="unused-test-hash",
        name="Selecting User",
    )
    session.add(selecting_user)
    session.commit()

    response = client.post(
        "/api/v1/me/assignment",
        json={"route_id": route_a.id},
        headers=headers_for(selecting_user),
    )

    assert response.status_code == 201
    body = response.json()
    assert body["route"]["id"] == route_a.id
    assert body["vehicle"]["code"] == "BUS-003"
    assert body["vehicle"]["id"] == assignment_data["vehicles"]["BUS-003"].id


def test_user_without_assignment_can_select_once_and_me_route_then_works(
    client: TestClient,
    session: Session,
    assignment_data: dict[str, dict[str, object]],
) -> None:
    user = create_unassigned_user(session, "route-picker@example.com")
    headers = headers_for(user)
    assert client.get("/api/v1/me/route", headers=headers).status_code == 404

    selected = client.post(
        "/api/v1/me/assignment",
        json={"route_id": assignment_data["routes"]["B"].id},
        headers=headers,
    )
    route_response = client.get("/api/v1/me/route", headers=headers)
    second_selection = client.post(
        "/api/v1/me/assignment",
        json={"route_id": assignment_data["routes"]["A"].id},
        headers=headers,
    )

    assert selected.status_code == 201
    assert selected.json()["route"]["name"] == "Route B"
    assert selected.json()["vehicle"]["code"] == "BUS-002"
    assert route_response.status_code == 200
    assert route_response.json()["name"] == "Route B"
    assert second_selection.status_code == 409
    assert second_selection.json()["detail"] == "Route already selected"


def test_user_cannot_see_another_users_assignment(
    client: TestClient,
    session: Session,
    assignment_data: dict[str, dict[str, object]],
) -> None:
    user_a = create_unassigned_user(session, "route-a@example.com")
    user_b = create_unassigned_user(session, "route-b@example.com")
    client.post(
        "/api/v1/me/assignment",
        json={"route_id": assignment_data["routes"]["A"].id},
        headers=headers_for(user_a),
    )

    route_response = client.get(
        "/api/v1/me/route",
        headers=headers_for(user_b),
    )
    vehicle_response = client.get(
        "/api/v1/me/vehicle",
        headers=headers_for(user_b),
    )

    assert route_response.status_code == 404
    assert vehicle_response.status_code == 404


def test_two_users_can_share_the_only_vehicle_on_a_route(
    client: TestClient,
    session: Session,
) -> None:
    route = Route(
        name="Shared route",
        description="Only one vehicle",
        start_name="Start",
        end_name="End",
    )
    vehicle = Vehicle(
        code="BUS-SHARED",
        plate="TEST-SHARED",
        mqtt_id="test-shared",
        route=route,
    )
    user_a = User(
        email="shared-a@example.com",
        password_hash="unused-test-hash",
        name="Shared A",
    )
    user_b = User(
        email="shared-b@example.com",
        password_hash="unused-test-hash",
        name="Shared B",
    )
    session.add_all([route, vehicle, user_a, user_b])
    session.commit()

    response_a = client.post(
        "/api/v1/me/assignment",
        json={"route_id": route.id},
        headers=headers_for(user_a),
    )
    response_b = client.post(
        "/api/v1/me/assignment",
        json={"route_id": route.id},
        headers=headers_for(user_b),
    )

    assert response_a.status_code == response_b.status_code == 201
    assert response_a.json()["vehicle"]["code"] == "BUS-SHARED"
    assert response_b.json()["vehicle"]["code"] == "BUS-SHARED"
    assert client.get(
        "/api/v1/me/vehicle",
        headers=headers_for(user_a),
    ).json()["code"] == "BUS-SHARED"
    assert client.get(
        "/api/v1/me/vehicle",
        headers=headers_for(user_b),
    ).json()["code"] == "BUS-SHARED"
    assert session.scalar(
        select(func.count()).select_from(Assignment).where(
            Assignment.vehicle_id == vehicle.id
        )
    ) == 2


def test_assignment_selection_rejects_extra_fields(
    client: TestClient,
    session: Session,
) -> None:
    user = create_unassigned_user(session, "extra-assignment@example.com")

    response = client.post(
        "/api/v1/me/assignment",
        json={"route_id": 1, "user_id": user.id},
        headers=headers_for(user),
    )

    assert response.status_code == 422
