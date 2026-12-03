"""Validated foundation configuration; unsupported live mode fails closed."""

from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="DEVLOOP_", env_file=".env", extra="ignore", hide_input_in_errors=True
    )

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
    worker_poll_seconds: int = Field(default=2, ge=1, le=3600)
    runner_image: str = "local/devloop-runner:development"
    runner_slots: int = Field(default=4, ge=1, le=16)
    job_timeout_seconds: int = Field(default=60, ge=5, le=300)
    connection_state_dir: Path = Path("/var/lib/devloop-connections")
    github_state_dir: Path = Path("/var/lib/devloop-github")
    operator_proxy_secret: SecretStr | None = None
    operator_api_token: SecretStr | None = None
    csrf_secret: SecretStr | None = None

    @field_validator("public_base_url")
    @classmethod
    def canonical_origin(cls, value: str) -> str:
        parsed = urlsplit(value)
        if (
            parsed.scheme not in ("http", "https")
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.path not in ("", "/")
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("Use an HTTP(S) origin without credentials, path, query or fragment")
        return value.rstrip("/")

    @field_validator("operator_proxy_secret", "operator_api_token", "csrf_secret")
    @classmethod
    def strong_secret(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None and not value.get_secret_value():
            return None
        if value is not None and len(value.get_secret_value()) < 32:
            raise ValueError("Operator and CSRF secrets must contain at least 32 characters")
        return value

    @field_validator("database_url")
    @classmethod
    def require_postgresql(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().startswith("postgresql+psycopg://"):
            raise ValueError("Use a postgresql+psycopg URL; PostgreSQL is the supported database")
        return value

    @property
    def host_names(self) -> list[str]:
        return [host.strip() for host in self.allowed_hosts.split(",") if host.strip()]
