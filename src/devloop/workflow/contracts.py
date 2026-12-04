"""Validated workspace inputs and public API outputs; no HTTP dependencies."""

import ipaddress
import re
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from devloop.workflow.templates import TemplateId

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
CredentialRef = Annotated[str, StringConstraints(pattern=r"^$|^[A-Z][A-Z0-9_]{2,63}$")]
Kind = Literal["github", "codex", "ssh"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    @field_validator("*")
    @classmethod
    def reject_control_characters(cls, value):
        if isinstance(value, str) and any(ord(c) < 32 and c not in "\n\r\t" for c in value):
            raise ValueError("Control characters are not allowed")
        return value


class ProjectInput(Input):
    name: Name
    description: str = Field(default="", max_length=2000)
    repository: str = Field(
        default="", pattern=r"^$|^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", max_length=200
    )

    @field_validator("repository")
    @classmethod
    def separate_target(cls, value: str) -> str:
        if value.casefold() == "thibaultleveau/infinite_app_builder":
            raise ValueError("DevLoop is the platform; select a separate target repository")
        return value


class ProjectCreate(ProjectInput):
    repository: str = Field(pattern=r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", max_length=200)
    directory: str = Field(min_length=1, max_length=500)
    github_job_id: UUID
    ssh_job_id: UUID


class ProjectUpdate(ProjectInput):
    version: int = Field(ge=1)


class FolderInput(Input):
    name: Name


class ChatInput(Input):
    is_decision: bool = True
    title: str = Field(default="", max_length=160)
    folder_id: UUID | None = None
    message: str = Field(min_length=1, max_length=12000)


class MessageInput(Input):
    is_decision: bool = True
    body: str = Field(min_length=1, max_length=12000)


class ChatUpdate(Input):
    title: Annotated[str, StringConstraints(min_length=1, max_length=160)]
    folder_id: UUID | None = None
    version: int = Field(ge=1)


class LoopInput(Input):
    version: int = Field(default=0, ge=0)
    template_id: TemplateId | Literal["custom"] = "custom"
    template_version: Literal[1] = 1
    objective: str = Field(default="", max_length=4000)
    instruction: str = Field(default="", max_length=4000)
    cadence: Literal["manual", "interval"] = "manual"
    interval_minutes: int = Field(default=60, ge=5, le=10080)
    max_iterations: int = Field(default=5, ge=1, le=100)
    max_runtime_minutes: int = Field(default=30, ge=1, le=480)
    max_concurrency: int = Field(default=2, ge=1, le=16)
    stop_on_failure: bool = True

    @field_validator("template_version", mode="before")
    @classmethod
    def form_template_version(cls, value):
        return 1 if value == "1" else value

    @model_validator(mode="after")
    def template_requires_objective(self):
        if self.template_id != "custom" and not self.objective:
            raise ValueError("An application objective is required when choosing a template")
        return self


class GitHubConfig(Input):
    owner: str = Field(default="", pattern=r"^$|^[A-Za-z0-9][A-Za-z0-9-]{0,38}$")
    credential_ref: CredentialRef = ""


class CodexConfig(Input):
    model: str = Field(default="", pattern=r"^[A-Za-z0-9_.-]{0,80}$")
    reasoning_effort: Literal["low", "medium", "high", "xhigh"] = "medium"
    credential_ref: CredentialRef = ""


class SSHConfig(Input):
    host: str = Field(default="", max_length=253)
    port: int = Field(default=22, ge=1, le=65535)
    username: str = Field(default="", pattern=r"^$|^[a-zA-Z_][a-zA-Z0-9_-]{0,31}$")
    base_path: str = Field(default="", max_length=500)
    host_fingerprint: str = Field(default="", pattern=r"^$|^SHA256:[A-Za-z0-9+/]{43}=?$")
    credential_ref: CredentialRef = ""

    @field_validator("host")
    @classmethod
    def valid_host(cls, value: str) -> str:
        if not value:
            return value
        try:
            ipaddress.ip_address(value)
        except ValueError:
            labels = value.split(".")
            if not all(
                re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", p) for p in labels
            ):
                raise ValueError(
                    "Enter a hostname or IP address, without a URL or command"
                ) from None
        return value

    @field_validator("base_path")
    @classmethod
    def absolute_path(cls, value: str) -> str:
        if value and (
            not value.startswith("/") or ".." in value.split("/") or any(ord(c) < 32 for c in value)
        ):
            raise ValueError("Use an absolute directory without parent traversal")
        return value


class GitHubInput(Input):
    kind: Literal["github"]
    version: int = Field(default=0, ge=0)
    config: GitHubConfig


class CodexInput(Input):
    kind: Literal["codex"]
    version: int = Field(default=0, ge=0)
    config: CodexConfig


class SSHInput(Input):
    kind: Literal["ssh"]
    version: int = Field(default=0, ge=0)
    config: SSHConfig


IntegrationInput = Annotated[GitHubInput | CodexInput | SSHInput, Field(discriminator="kind")]


class Record(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    created_at: datetime


class Project(Record):
    source: dict = Field(default_factory=dict)
    name: str
    description: str
    repository: str
    version: int
    updated_at: datetime


class Folder(Record):
    project_id: UUID
    name: str


class Chat(Record):
    project_id: UUID
    folder_id: UUID | None
    title: str
    version: int
    updated_at: datetime
    execution_status: Literal["unavailable"] = "unavailable"


class Message(Record):
    is_decision: bool = False
    chat_id: UUID
    body: str
    role: Literal["user"] = "user"


class LoopSettings(LoopInput):
    project_id: UUID
    execution_enabled: Literal[False] = False


class Integration(BaseModel):
    kind: Kind
    version: int
    config: GitHubConfig | CodexConfig | SSHConfig
    connection_status: Literal["not_connected"] = "not_connected"


class ErrorBody(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorBody


class DecisionsInput(Input):
    version: int = Field(ge=0)
    document: str = Field(max_length=60000)


class DecisionsView(DecisionsInput):
    project_id: UUID
    markdown: str
