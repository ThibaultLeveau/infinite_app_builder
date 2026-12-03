"""Project source requests; all provider I/O runs in the existing trusted services."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from devloop.workflow.contracts import Input, SSHConfig

SOURCE_ACTIONS = ("repositories", "directories", "create_repository")


class SourceInput(Input):
    action: Literal["repositories", "directories", "create_repository"]
    path: str = Field(default="", max_length=500)
    name: str = Field(default="", max_length=100, pattern=r"^$|^[A-Za-z0-9_.-]+$")
    visibility: Literal["private", "public"] = "private"

    @model_validator(mode="after")
    def valid_action(self):
        if self.action == "directories":
            SSHConfig(base_path=self.path)
            if self.name or "visibility" in self.model_fields_set:
                raise ValueError("Only a directory path is accepted")
        elif self.path:
            raise ValueError("A directory path is only valid for folder browsing")
        if self.action == "create_repository":
            if not self.name or self.name in (".", "..") or self.name.endswith(".git"):
                raise ValueError("Enter a repository name without a .git suffix")
        elif self.name or "visibility" in self.model_fields_set:
            raise ValueError("Name and visibility are only valid for a new repository")
        return self


class SourceJob(BaseModel):
    id: UUID
    kind: Literal["github", "ssh"]
    action: Literal["repositories", "directories", "create_repository"]
    status: Literal["queued", "running", "completed", "failed", "cancelled"]
    result: dict = Field(default_factory=dict)
    created_at: datetime
    finished_at: datetime | None = None


class Sources:
    def __init__(self, repository):
        self.repository = repository

    def request(self, data, key):
        return SourceJob(**self.repository.enqueue_source(data.model_dump(), str(key)))

    def job(self, identity):
        return SourceJob(**self.repository.source_job(str(identity)))
