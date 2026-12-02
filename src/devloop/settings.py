"""Validated foundation configuration; unsupported live mode fails closed."""

from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="DEVLOOP_", env_file=".env", extra="ignore")

    environment: Literal["local", "development", "test"] = "local"
    mode: Literal["demo"] = "demo"
    database_url: SecretStr = SecretStr(
        "postgresql+psycopg://devloop:devloop-local-only@127.0.0.1:55432/devloop"
    )
    public_base_url: str = "http://localhost:8010"
    allowed_hosts: str = "localhost,127.0.0.1,testserver"
    revision: str = "development"
    docs_dir: Path = Path("site")
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    worker_poll_seconds: int = Field(default=60, ge=1, le=3600)

    @field_validator("database_url")
    @classmethod
    def require_postgresql(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().startswith("postgresql+psycopg://"):
            raise ValueError("Use a postgresql+psycopg URL; PostgreSQL is the supported database")
        return value

    @property
    def host_names(self) -> list[str]:
        return [host.strip() for host in self.allowed_hosts.split(",") if host.strip()]
