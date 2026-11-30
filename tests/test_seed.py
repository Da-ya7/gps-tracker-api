import pytest
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

import scripts.seed as seed_module
from app.models import Assignment, Route, RoutePoint, User, Vehicle


def test_seed_is_idempotent_and_hashes_environment_password(
    test_engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session_factory = sessionmaker(bind=test_engine, expire_on_commit=False)
    monkeypatch.setattr(seed_module, "SessionLocal", session_factory)
    monkeypatch.setattr(
        seed_module.settings,
        "seed_demo_password",
        SecretStr("UniqueTestSeedPassword!2026"),
    )

    seed_module.seed_data()
    seed_module.seed_data()

    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(User)) == 3
        assert session.scalar(select(func.count()).select_from(Route)) == 2
        assert session.scalar(select(func.count()).select_from(RoutePoint)) == 6
        assert session.scalar(select(func.count()).select_from(Vehicle)) == 3
        assert session.scalar(select(func.count()).select_from(Assignment)) == 3
        seeded_user = session.scalar(
            select(User).where(User.email == "user1@example.com")
        )
        assert seeded_user is not None
        assert seeded_user.password_hash != "UniqueTestSeedPassword!2026"
        assert seed_module.password_context.verify(
            "UniqueTestSeedPassword!2026",
            seeded_user.password_hash,
        )


def test_seed_refuses_to_create_users_without_configured_password(
    test_engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session_factory = sessionmaker(bind=test_engine, expire_on_commit=False)
    monkeypatch.setattr(seed_module, "SessionLocal", session_factory)
    monkeypatch.setattr(seed_module.settings, "seed_demo_password", None)

    with pytest.raises(RuntimeError, match="SEED_DEMO_PASSWORD"):
        seed_module.seed_data()

    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(User)) == 0
