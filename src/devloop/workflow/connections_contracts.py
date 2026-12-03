"""Public setup contracts; short-lived challenges have a separate protected view."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, SecretStr

from devloop.workflow.contracts import Input, Kind, SSHConfig


class ConnectionInput(Input):
    action: Literal["start", "complete", "verify", "test", "cancel", "disconnect"]
    version: int = Field(ge=0)
    owner: str = Field(default="", pattern=r"^$|^[A-Za-z0-9][A-Za-z0-9-]{0,38}$")
    repository: str = Field(default="", pattern=r"^$|^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
    model: str = Field(default="", pattern=r"^[A-Za-z0-9_.-]{0,80}$")
    ssh: SSHConfig | None = None
    code: SecretStr | None = None
    state: SecretStr | None = None


class ConnectionView(BaseModel):
    kind: Kind
    version: int = 0
    status: Literal["disconnected", "pending", "needs_action", "connected", "error"]
    config: dict = Field(default_factory=dict)
    details: dict = Field(default_factory=dict)
    message: str = ""
    verified_at: datetime | None = None
    verification_current: bool = False
    service_available: bool = False


class ConnectionsView(BaseModel):
    service_available: bool
    connections: list[ConnectionView]
    live_execution_enabled: Literal[False] = False


class ConnectionReceipt(BaseModel):
    job_id: UUID
    kind: Kind
    generation: int


class SetupChallenge(BaseModel):
    kind: Kind
    expires_at: datetime | None = None
    data: dict = Field(default_factory=dict)
