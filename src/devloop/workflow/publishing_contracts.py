"""Bounded, reviewable GitHub writes; no code execution or release policy inputs."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from devloop.workflow.contracts import Input


class FileChange(Input):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)
    path: str = Field(min_length=1, max_length=240)
    content: str = Field(max_length=12000)

    @field_validator("path")
    @classmethod
    def regular_path(cls, value):
        parts = value.split("/")
        if (
            any(p in ("", ".", "..") or p.casefold() == ".git" for p in parts)
            or "\\" in value
            or any(ord(c) < 32 or ord(c) == 127 for c in value)
            or value.casefold().startswith(".github/workflows/")
        ):
            raise ValueError("Use a relative file path outside .git and .github/workflows")
        return value


class PublicationInput(Input):
    kind: Literal["issue", "pull_request"]
    connection_version: int = Field(ge=0)
    repository: str = Field(pattern=r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", max_length=160)
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(default="", max_length=4000)
    files: list[FileChange] = Field(default_factory=list, max_length=10)

    @model_validator(mode="after")
    def scope(self):
        if self.repository.casefold() == "thibaultleveau/infinite_app_builder":
            raise ValueError("DevLoop is the platform; select a separate target repository")
        if bool(self.files) != (self.kind == "pull_request"):
            raise ValueError("Draft PRs require files; issues cannot include file changes")
        paths = [f.path for f in self.files]
        if len(set(paths)) != len(paths) or any(
            a.startswith(b + "/") for a in paths for b in paths if a != b
        ):
            raise ValueError("File paths must be unique and cannot contain one another")
        if sum(len(f.content.encode()) for f in self.files) > 24000:
            raise ValueError("Keep the combined file contents within 24 KB")
        return self


class PublicationAction(Input):
    action: Literal["publish", "reconcile"]
    version: int = Field(ge=1)


class PublicationView(BaseModel):
    id: UUID
    created_at: datetime
    version: int
    kind: Literal["issue", "pull_request"]
    repository: str
    title: str
    body: str
    files: list[FileChange]
    status: Literal["draft", "queued", "running", "completed", "attention"]
    message: str
    result: dict = Field(default_factory=dict)
    base_commit: str | None = None
    commit: str | None = None
