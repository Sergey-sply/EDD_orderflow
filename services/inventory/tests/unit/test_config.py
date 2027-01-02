import os

import pytest
from pydantic import ValidationError

from src.infrastructure.core.config import InventorySettings


@pytest.fixture
def database_env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    for key in os.environ.copy():
        if key.upper() == "INVENTORY_DB" or key.upper().startswith("INVENTORY_DB__"):
            monkeypatch.delenv(key)

    monkeypatch.setenv("INVENTORY_DB__HOST", "127.0.0.1")
    monkeypatch.setenv("INVENTORY_DB__PORT", "5433")
    monkeypatch.setenv("INVENTORY_DB__NAME", "inventory_db")
    monkeypatch.setenv("INVENTORY_DB__USER", "inventory_user")
    monkeypatch.setenv("INVENTORY_DB__PASSWORD", "test@%:/password")
    return monkeypatch


@pytest.mark.parametrize(("host", "port"), [("127.0.0.1", 5433), ("postgres", 5432)])
def test_database_url_uses_inventory_settings_and_hides_password(
    database_env: pytest.MonkeyPatch, host: str, port: int
) -> None:
    database_env.setenv("INVENTORY_DB__HOST", host)
    database_env.setenv("INVENTORY_DB__PORT", str(port))
    settings = InventorySettings()
    url = settings.db.sqlalchemy_url

    assert url.drivername == "postgresql+asyncpg"
    assert (url.host, url.port) == (host, port)
    assert (url.database, url.username) == ("inventory_db", "inventory_user")
    assert url.password == "test@%:/password"
    assert url.password not in repr(settings)
    assert url.password not in str(url)


def test_missing_database_password_is_rejected(database_env: pytest.MonkeyPatch) -> None:
    database_env.delenv("INVENTORY_DB__PASSWORD")

    with pytest.raises(ValidationError) as error:
        InventorySettings()

    assert error.value.errors(include_input=False)[0]["loc"] == ("db", "password")


@pytest.mark.parametrize(
    ("field", "value"),
    [("host", " "), ("port", "65536"), ("port", "invalid"), ("password", "")],
)
def test_invalid_database_settings(database_env: pytest.MonkeyPatch, field: str, value: str) -> None:
    database_env.setenv(f"INVENTORY_DB__{field.upper()}", value)

    with pytest.raises(ValidationError) as error:
        InventorySettings()

    assert error.value.errors(include_input=False)[0]["loc"] == ("db", field)
