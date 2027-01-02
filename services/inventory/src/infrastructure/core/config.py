from typing import Annotated

from pydantic import BaseModel, Field, SecretStr, StringConstraints
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL

NonEmptyString = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class DatabaseSettings(BaseModel):
    host: NonEmptyString
    port: int = Field(default=5432, ge=1, le=65535)
    name: NonEmptyString
    user: NonEmptyString
    password: SecretStr = Field(min_length=1)

    @property
    def sqlalchemy_url(self) -> URL:
        return URL.create(
            "postgresql+asyncpg",
            username=self.user,
            password=self.password.get_secret_value(),
            host=self.host,
            port=self.port,
            database=self.name,
        )


class InventorySettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="INVENTORY_",
        env_nested_delimiter="__",
        hide_input_in_errors=True,
    )

    db: DatabaseSettings
