"""Versioned workflow requests and read models, shared by HTML and API."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from devloop.workflow.contracts import Input

FIXTURE_OBJECTIVE = "Let me complete a task and keep it completed after reload."


class RunInput(Input):
    objective: str = Field(default=FIXTURE_OBJECTIVE, min_length=1, max_length=500)
    scenario: Literal["success", "revision", "failure"] = "revision"
    priority: int = Field(default=2, ge=1, le=4)
    max_iterations: int = Field(default=3, ge=1, le=10)
    max_runtime_minutes: int = Field(default=5, ge=1, le=60)
    max_attempts: int = Field(default=2, ge=1, le=3)
    max_invocations: int = Field(default=50, ge=1, le=200)
    stop_on_failure: bool = False


class ControlInput(Input):
    action: Literal["pause", "resume", "cancel"]
    version: int = Field(ge=1)


class CapacityInput(Input):
    maximum: int = Field(ge=1, le=16)
    version: int = Field(ge=1)


class RunView(BaseModel):
    id: UUID
    project_id: UUID
    objective: str
    scenario: str
    state: str
    reason: str
    priority: int
    max_iterations: int
    max_attempts: int
    max_invocations: int
    stop_on_failure: bool
    deadline: datetime
    sequence: int
    version: int
    created_at: datetime
    finished_at: datetime | None
    mode: Literal["fixture"] = "fixture"


class NodeView(BaseModel):
    key: str
    role: str
    title: str
    task_key: str
    iteration: int
    lane: int
    state: str
    attempt_count: int
    output: dict | None


class EdgeView(BaseModel):
    source: str
    target: str
    kind: str


class EventView(BaseModel):
    sequence: int
    kind: str
    node_key: str | None
    message: str
    created_at: datetime


class AttemptView(BaseModel):
    id: UUID
    node_key: str
    generation: int
    state: str
    lease_until: datetime
    created_at: datetime
    finished_at: datetime | None
    reason: str


class CapacityView(BaseModel):
    maximum: int
    version: int
    occupied: int
    runner_online: bool
    worker_online: bool
    publisher_online: bool


class Snapshot(BaseModel):
    run: RunView
    nodes: list[NodeView]
    edges: list[EdgeView]
    attempts: list[AttemptView]
    events: list[EventView]
    capacity: CapacityView
    publication: dict | None
    cursor: int
    server_time: datetime
