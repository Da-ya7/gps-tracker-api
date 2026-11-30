from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import create_access_token, hash_password
from app.models import User


def create_user(
    session: Session,
    *,
    email: str = "user1@example.com",
    is_active: bool = True,
) -> User:
    user = User(
        email=email,
        password_hash=hash_password("DemoPassword!"),
        name="Demo User",
        is_active=is_active,
    )
    session.add(user)
    session.commit()
    return user


def test_login_with_valid_credentials_returns_bearer_token(
    client: TestClient,
    session: Session,
) -> None:
    create_user(session)

    response = client.post(
        "/api/v1/auth/login",
        json={"email": "user1@example.com", "password": "DemoPassword!"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    payload = jwt.decode(
        body["access_token"],
        settings.secret_key.get_secret_value(),
        algorithms=[settings.algorithm],
    )
    assert payload["sub"] == "1"
    assert "iat" in payload
    assert "exp" in payload
    assert "password" not in payload
    assert "password_hash" not in payload


@pytest.mark.parametrize(
    "email,password",
    [
        ("user1@example.com", "incorrect"),
        ("unknown@example.com", "DemoPassword!"),
    ],
)
def test_login_rejects_unknown_or_incorrect_credentials_generically(
    client: TestClient,
    session: Session,
    email: str,
    password: str,
) -> None:
    create_user(session)

    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid email or password"
    assert response.headers["www-authenticate"] == "Bearer"


def test_login_rejects_inactive_user(client: TestClient, session: Session) -> None:
    create_user(session, is_active=False)

    response = client.post(
        "/api/v1/auth/login",
        json={"email": "user1@example.com", "password": "DemoPassword!"},
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "Inactive user"


def test_login_validates_email_format(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "not-an-email", "password": "DemoPassword!"},
    )

    assert response.status_code == 422


def test_me_returns_authenticated_user_without_password_hash(
    client: TestClient,
    session: Session,
) -> None:
    user = create_user(session)

    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {create_access_token(user.id)}"},
    )

    assert response.status_code == 200
    assert response.json()["email"] == user.email
    assert response.json()["name"] == user.name
    assert response.json()["is_active"] is True
    assert "password_hash" not in response.json()
    assert "password" not in response.json()


def test_me_rejects_missing_token(client: TestClient) -> None:
    response = client.get("/api/v1/auth/me")

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize(
    "token",
    [
        "not-a-jwt",
        jwt.encode(
            {
                "sub": "1",
                "iat": datetime.now(timezone.utc) - timedelta(hours=2),
                "exp": datetime.now(timezone.utc) - timedelta(hours=1),
            },
            settings.secret_key.get_secret_value(),
            algorithm=settings.algorithm,
        ),
        jwt.encode(
            {
                "sub": "1",
                "iat": datetime.now(timezone.utc),
                "exp": datetime.now(timezone.utc) + timedelta(minutes=10),
            },
            "wrong-test-signing-secret-that-is-at-least-32-bytes-long",
            algorithm=settings.algorithm,
        ),
    ],
    ids=["malformed", "expired", "invalid-signature"],
)
def test_me_rejects_invalid_tokens(client: TestClient, token: str) -> None:
    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_me_rejects_inactive_user(client: TestClient, session: Session) -> None:
    user = create_user(session, is_active=False)

    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {create_access_token(user.id)}"},
    )

    assert response.status_code == 401


def test_me_rejects_token_for_deleted_or_nonexistent_user(client: TestClient) -> None:
    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {create_access_token(987654)}"},
    )

    assert response.status_code == 401


def test_swagger_schema_includes_authentication_endpoints(client: TestClient) -> None:
    response = client.get("/openapi.json")

    assert response.status_code == 200
    paths = response.json()["paths"]
    assert "/api/v1/auth/login" in paths
    assert "/api/v1/auth/me" in paths
