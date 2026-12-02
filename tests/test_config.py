import hashlib

import pytest
from pydantic import ValidationError

from app.core.config import Settings


def _secret(label: str) -> str:
    return hashlib.sha512(label.encode("utf-8")).hexdigest()


def production_settings_values(ca_file: str) -> dict[str, object]:
    mysql_password = _secret("database user")
    return {
        "app_env": "production",
        "debug": False,
        "log_level": "INFO",
        "cors_allowed_origins": "https://fleet.company.test",
        "database_url": (
            f"mysql+pymysql://gps_user:{mysql_password}@mysql:3306/gps_tracker"
        ),
        "mysql_database": "gps_tracker",
        "mysql_user": "gps_user",
        "mysql_password": mysql_password,
        "secret_key": _secret("jwt signing"),
        "gps_ingest_api_key": _secret("gps ingestion"),
        "mqtt_broker_host": "mosquitto",
        "mqtt_broker_port": 8883,
        "mqtt_username": "gps_backend",
        "mqtt_password": _secret("mqtt credentials"),
        "mqtt_tls_ca_cert": ca_file,
    }


def test_production_settings_accept_secure_values(tmp_path) -> None:
    ca_file = tmp_path / "ca.crt"
    ca_file.write_text("test certificate", encoding="utf-8")

    settings = Settings(
        _env_file=None,
        **production_settings_values(str(ca_file)),
    )

    assert settings.app_env == "production"
    assert settings.cors_origins == ["https://fleet.company.test"]
    assert settings.access_token_expire_minutes <= 60
    assert settings.api_docs_enabled is False


@pytest.mark.parametrize(
    "changes",
    [
        {"secret_key": "replace_with_a_random_secret_at_least_32_characters_long"},
        {"debug": True},
        {"log_level": "DEBUG"},
        {"mqtt_broker_host": "localhost"},
        {"cors_allowed_origins": "*"},
        {"cors_allowed_origins": "http://fleet.company.test"},
        {"mqtt_tls_ca_cert": "missing-ca.crt"},
        {"mqtt_username": None},
    ],
)
def test_production_settings_reject_insecure_values(
    tmp_path,
    changes: dict[str, object],
) -> None:
    ca_file = tmp_path / "ca.crt"
    ca_file.write_text("test certificate", encoding="utf-8")
    values = production_settings_values(str(ca_file))
    values.update(changes)

    with pytest.raises(ValidationError, match="Invalid production configuration"):
        Settings(_env_file=None, **values)


def test_production_settings_require_a_non_root_database_account(tmp_path) -> None:
    ca_file = tmp_path / "ca.crt"
    ca_file.write_text("test certificate", encoding="utf-8")
    values = production_settings_values(str(ca_file))
    values["database_url"] = (
        f"mysql+pymysql://root:{_secret('database user')}@mysql:3306/gps_tracker"
    )

    with pytest.raises(ValidationError, match="application database account"):
        Settings(_env_file=None, **values)


def test_production_settings_require_matching_database_credentials(tmp_path) -> None:
    ca_file = tmp_path / "ca.crt"
    ca_file.write_text("test certificate", encoding="utf-8")
    values = production_settings_values(str(ca_file))
    values["mysql_password"] = _secret("different application password")

    with pytest.raises(ValidationError, match="must match MYSQL_DATABASE"):
        Settings(_env_file=None, **values)


def test_development_settings_keep_docs_configuration_compatible() -> None:
    settings = Settings(
        _env_file=None,
        app_env="development",
        database_url="sqlite://",
        secret_key=_secret("development jwt"),
        gps_ingest_api_key=_secret("development gps"),
    )

    assert settings.app_env == "development"
    assert settings.api_docs_enabled is True


def test_route_progress_thresholds_must_be_positive() -> None:
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            database_url="sqlite://",
            secret_key=_secret("development jwt"),
            gps_ingest_api_key=_secret("development gps"),
            route_off_route_threshold_m=0,
        )
