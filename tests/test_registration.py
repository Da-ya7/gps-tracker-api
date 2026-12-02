import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core import rate_limit
from app.core.security import hash_password
from app.models import User
import app.services.auth_service as auth_service


def register_payload(**changes: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "name": "  New Driver  ",
        "email": " New.Driver@Example.com ",
        "password": "safe-password-123",
    }
    payload.update(changes)
    return payload


def test_registration_creates_active_unassigned_user_and_token_works(
    client: TestClient,
) -> None:
    response = client.post("/api/v1/auth/register", json=register_payload())

    assert response.status_code == 201
    body = response.json()
    assert body["token_type"] == "bearer"
    profile = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {body['access_token']}"},
    )
    assert profile.status_code == 200
    assert profile.json()["name"] == "New Driver"
    assert profile.json()["email"] == "new.driver@example.com"
    assert profile.json()["is_active"] is True
    assert "password_hash" not in profile.json()
    assert client.get(
        "/api/v1/me/route",
        headers={"Authorization": f"Bearer {body['access_token']}"},
    ).status_code == 404


def test_registration_rejects_case_insensitive_duplicate_email(
    client: TestClient,
) -> None:
    assert client.post("/api/v1/auth/register", json=register_payload()).status_code == 201
    response = client.post(
        "/api/v1/auth/register",
        json=register_payload(email="NEW.DRIVER@example.com"),
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "Email already registered"


@pytest.mark.parametrize(
    "password",
    [
        "short",
        "x" * 73,
        "é" * 37,
        "new.driver@example.com",
    ],
)
def test_registration_rejects_invalid_password(
    client: TestClient,
    password: str,
) -> None:
    response = client.post(
        "/api/v1/auth/register",
        json=register_payload(password=password),
    )

    assert response.status_code == 422


def test_registration_rejects_extra_fields_and_blank_name(
    client: TestClient,
) -> None:
    extra_field = client.post(
        "/api/v1/auth/register",
        json=register_payload(is_admin=True),
    )
    blank_name = client.post(
        "/api/v1/auth/register",
        json=register_payload(name="   "),
    )

    assert extra_field.status_code == 422
    assert blank_name.status_code == 422


def test_login_normalizes_email_case(client: TestClient, session: Session) -> None:
    session.add(
        User(
            name="Case User",
            email="case.user@example.com",
            password_hash=hash_password("safe-password"),
        )
    )
    session.commit()

    response = client.post(
        "/api/v1/auth/login",
        json={"email": "CASE.USER@EXAMPLE.COM", "password": "safe-password"},
    )

    assert response.status_code == 200


def test_unknown_login_runs_dummy_password_verification(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, str]] = []

    def fake_verify(plain_password: str, hashed_password: str) -> bool:
        calls.append((plain_password, hashed_password))
        return False

    monkeypatch.setattr(auth_service, "verify_password", fake_verify)
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "unknown@example.com", "password": "some-password"},
    )

    assert response.status_code == 401
    assert calls == [
        ("some-password", auth_service._DUMMY_PASSWORD_HASH),
    ]


def test_register_and_login_are_rate_limited_per_ip(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(rate_limit.settings, "app_env", "development")
    monkeypatch.setattr(rate_limit.settings, "auth_rate_limit_per_minute", 1)
    monkeypatch.setattr(rate_limit.settings, "auth_rate_limit_window_seconds", 60)
    monkeypatch.setattr(rate_limit, "_request_times", {})

    registration = client.post(
        "/api/v1/auth/register",
        json=register_payload(email="rate-limited@example.com"),
    )
    blocked_registration = client.post(
        "/api/v1/auth/register",
        json=register_payload(email="another@example.com"),
    )
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "unknown@example.com", "password": "some-password"},
    )
    blocked_login = client.post(
        "/api/v1/auth/login",
        json={"email": "unknown@example.com", "password": "some-password"},
    )

    assert registration.status_code == 201
    assert blocked_registration.status_code == 429
    assert int(blocked_registration.headers["retry-after"]) > 0
    assert login.status_code == 401
    assert blocked_login.status_code == 429
