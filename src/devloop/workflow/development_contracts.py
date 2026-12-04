"""Operator-selected static target configuration and explicit lifecycle controls."""

from datetime import datetime
from pathlib import PurePosixPath
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import BaseModel, Field, computed_field, field_validator

from devloop.agents.development import MAX_PARALLEL_DEVELOPERS, parallel_developer_limit
from devloop.workflow.changelog import ChangelogEntry
from devloop.workflow.contracts import Input


class DevelopmentConfig(Input):
    version: int = Field(default=0, ge=0)
    directory: str = Field(min_length=1, max_length=400)
    port: int = Field(ge=1024, le=65535)
    public_url: str = Field(default="", max_length=500)
    proxy_socket: str = Field(default="", max_length=100)
    unlimited: bool = Field(
        default=False,
        description=(
            "Explicit project opt-in: no cycle time, model-call or correction limits. "
            "Usage remains recorded."
        ),
    )
    max_model_calls: int = Field(default=20, ge=4, le=100)
    max_tokens: int | None = Field(
        default=None,
        ge=0,
        deprecated=True,
        description="Ignored compatibility field. Development has no token limit.",
    )
    reasoning_effort: Literal["low", "medium", "high", "xhigh", "max"] = "xhigh"
    codex_timeout_minutes: int | None = Field(default=None, ge=1, le=1440)
    parallel_developers: int = Field(default=1, ge=1, le=MAX_PARALLEL_DEVELOPERS)
    cycle_delay_seconds: int = Field(default=0, ge=0, le=3600)
    idle_minutes: int = Field(default=30, ge=5, le=10080)

    @field_validator("directory")
    @classmethod
    def selected_directory(cls, value):
        if (
            not value.startswith("/")
            or any(p in ("", ".", "..") for p in value.split("/")[1:])
            or "\\" in value
            or any(ord(c) < 32 for c in value)
            or any(
                p.startswith(".") or p == "dev.thibault-leveau.com"
                for p in PurePosixPath(value).parts[1:]
            )
        ):
            raise ValueError("Select a separate absolute target directory without traversal")
        return value

    @field_validator("public_url")
    @classmethod
    def target_url(cls, value):
        if value:
            url = urlsplit(value)
            if (
                url.scheme != "https"
                or not url.hostname
                or url.username
                or url.password
                or url.query
                or url.fragment
                or url.path not in ("", "/")
                or url.hostname == "dev.thibault-leveau.com"
            ):
                raise ValueError("Use the separate application's HTTPS origin")
        return value.rstrip("/")

    @field_validator("proxy_socket")
    @classmethod
    def selected_socket(cls, value):
        if value:
            cls.selected_directory(value)
            if not value.endswith(".sock"):
                raise ValueError("Use an explicitly provisioned .sock path for the reverse proxy")
        return value


class DevelopmentAction(Input):
    version: int = Field(ge=1)
    action: Literal[
        "start", "pause", "resume", "stop", "reconcile", "retry_candidate", "remove_limits"
    ]


class DevelopmentLoopView(BaseModel):
    project_id: UUID
    repository_key: str
    state: Literal["stopped", "running", "paused", "attention"]
    config: dict
    version: int
    cycle_count: int
    next_cycle_at: datetime
    reason: str

    @computed_field
    @property
    def effective_parallel_developers(self) -> int:
        return parallel_developer_limit(self.config)


class DevelopmentJobView(BaseModel):
    id: UUID
    cycle_id: UUID
    created_at: datetime
    sequence: int
    stage: str
    consumer: Literal["github", "codex", "runner", "ssh"]
    state: Literal["queued", "running", "reaping", "succeeded", "attention", "cancelled"]
    generation: int
    batch: int
    task: dict
    tokens: int
    token_limit: int = Field(description="Compatibility field: zero means no enforced token limit.")
    reason: str
    ready_at: datetime
    lease_until: datetime | None
    finished_at: datetime | None


class DevelopmentCycleView(BaseModel):
    id: UUID
    project_id: UUID
    created_at: datetime
    number: int
    state: Literal["running", "succeeded", "idle", "attention", "cancelled"]
    stage: str
    objective: str
    instruction: str
    template_id: str
    template_version: int
    context: dict
    iteration: int
    attempt_limit: int = Field(default=1, description="Zero means no correction limit.")
    tokens: int
    token_limit: int = Field(description="Compatibility field: zero means no enforced token limit.")
    model_call_limit: int = Field(description="Zero means no model-call limit.")
    model: str
    reasoning_effort: str | None
    codex_timeout_minutes: int | None = None
    model_calls: int
    deadline: datetime | None = Field(description="Null when cycle time limits are disabled.")
    finished_at: datetime | None
    reason: str
    jobs: list[DevelopmentJobView]


class DevelopmentSnapshot(BaseModel):
    loop: DevelopmentLoopView | None
    cycles: list[DevelopmentCycleView]
    latest_release: ChangelogEntry | None = None
    retry_candidate_available: bool = False
    reconcile_available: bool = False
    recovery_reason: str = ""
