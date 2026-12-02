"""Bounded agent proposals. These outputs never authorize execution or publication."""

from pathlib import PurePosixPath
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
TaskKey = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{0,47}$")]
Role = Literal["planner", "developer", "reviewer", "user"]


def relative_path(value: str) -> str:
    """Paths describe a checkout, never host locations, Git internals or globs."""
    if (
        not value
        or len(value) > 400
        or PurePosixPath(value).is_absolute()
        or any(part in ("", ".", "..") or part.casefold() == ".git" for part in value.split("/"))
        or any(ord(char) < 32 or char in "\\*?[]" for char in value)
    ):
        raise ValueError("Use a relative checkout path without traversal, Git internals or globs")
    return value


class AgentOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)


class PlannedTask(AgentOutput):
    key: TaskKey
    title: Title
    scope: Text
    acceptance_criteria: tuple[Title, ...] = Field(min_length=1, max_length=12)
    verification_plan: Text
    depends_on: tuple[TaskKey, ...] = Field(default=(), max_length=7)


class Plan(AgentOutput):
    summary: Text
    tasks: tuple[PlannedTask, ...] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def valid_dependencies(self) -> Self:
        keys = {task.key for task in self.tasks}
        if len(keys) != len(self.tasks):
            raise ValueError("Task keys must be unique")
        for task in self.tasks:
            if len(set(task.depends_on)) != len(task.depends_on):
                raise ValueError("Dependencies must be unique")
            if not set(task.depends_on) <= keys or task.key in task.depends_on:
                raise ValueError("Dependencies must reference other tasks in this plan")
        remaining = {task.key: set(task.depends_on) for task in self.tasks}
        while remaining:
            ready = {key for key, dependencies in remaining.items() if not dependencies}
            if not ready:
                raise ValueError("Task dependencies must be acyclic")
            remaining = {
                key: dependencies - ready
                for key, dependencies in remaining.items()
                if key not in ready
            }
        return self


class Development(AgentOutput):
    summary: Text
    changed_files: tuple[str, ...] = Field(max_length=100)
    handoff: Text

    @field_validator("changed_files")
    @classmethod
    def checkout_paths(cls, paths: tuple[str, ...]) -> tuple[str, ...]:
        if len(set(paths)) != len(paths):
            raise ValueError("Changed files must be unique")
        return tuple(relative_path(path) for path in paths)


class Finding(AgentOutput):
    title: Title
    severity: Literal["blocking", "nonblocking"]
    evidence: Text
    requested_change: Text


class Review(AgentOutput):
    summary: Text
    outcome: Literal["approved", "changes_requested", "blocked"]
    findings: tuple[Finding, ...] = Field(default=(), max_length=20)

    @model_validator(mode="after")
    def consistent_verdict(self) -> Self:
        if self.outcome == "approved" and any(f.severity == "blocking" for f in self.findings):
            raise ValueError("A review with blocking findings cannot approve the change")
        if self.outcome == "changes_requested" and not self.findings:
            raise ValueError("Changes requested must explain at least one finding")
        return self


class Journey(AgentOutput):
    name: Title
    outcome: Literal["passed", "failed", "unavailable"]
    expected: Text
    observed: Text
    evidence: Text


class UserEvaluation(AgentOutput):
    summary: Text
    journeys: tuple[Journey, ...] = Field(min_length=1, max_length=12)
    findings: tuple[Finding, ...] = Field(default=(), max_length=20)


OUTPUT_MODELS: dict[Role, type[AgentOutput]] = {
    "planner": Plan,
    "developer": Development,
    "reviewer": Review,
    "user": UserEvaluation,
}


def validate_output(role: Role, payload: str) -> AgentOutput:
    # Bound input before JSON parsing as well as after schema validation.
    if len(payload.encode("utf-8")) > 64 * 1024:
        raise ValueError("Agent output exceeds 64 KiB")
    return OUTPUT_MODELS[role].model_validate_json(payload)
