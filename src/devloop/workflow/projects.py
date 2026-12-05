"""One objective, one explicit target, one on/off control."""

from datetime import datetime
from pathlib import PurePosixPath
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from devloop.workflow.contracts import Input


class Target(Input):
    port: int = Field(ge=1024, le=65535)
    public_url: str = Field(min_length=1, max_length=500)
    proxy_socket: str = Field(default="", max_length=100)

    @field_validator("public_url")
    @classmethod
    def separate_origin(cls, value):
        url = urlsplit(value)
        if (
            url.scheme != "https"
            or not url.hostname
            or url.username
            or url.password
            or url.port
            or url.query
            or url.fragment
            or url.path not in ("", "/")
            or url.hostname == "dev.thibault-leveau.com"
        ):
            raise ValueError("Use the separate application's HTTPS origin")
        return value.rstrip("/")

    @field_validator("proxy_socket")
    @classmethod
    def socket_path(cls, value):
        if value:
            directory_path(value)
            if not value.endswith(".sock"):
                raise ValueError("Use a provisioned .sock path")
        return value


def directory_path(value):
    path = PurePosixPath(value)
    if (
        not path.is_absolute()
        or str(path) != value
        or "\\" in value
        or any(p.startswith(".") or p == "dev.thibault-leveau.com" for p in path.parts[1:])
        or any(ord(c) < 32 for c in value)
    ):
        raise ValueError("Choose a separate canonical target directory")
    return value


class ProjectInput(Input):
    name: str = Field(min_length=1, max_length=100)
    objective: str = Field(min_length=1, max_length=4000)
    target: Target


class ProjectCreate(ProjectInput):
    repository: str = Field(pattern=r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", max_length=200)
    directory: str = Field(min_length=1, max_length=400)
    github_job_id: UUID
    ssh_job_id: UUID

    @field_validator("repository")
    @classmethod
    def separate_repository(cls, value):
        if value.casefold() == "thibaultleveau/infinite_app_builder":
            raise ValueError("DevLoop is the platform; choose a separate target")
        return value

    _directory = field_validator("directory")(directory_path)


class ProjectUpdate(ProjectInput):
    version: int = Field(ge=1)


class Switch(Input):
    enabled: bool
    version: int = Field(ge=1)


class NextLoopPriority(Input):
    priority: str = Field(max_length=4000)
    version: int = Field(ge=1)


class ProjectView(BaseModel):
    id: UUID
    created_at: datetime
    updated_at: datetime
    name: str
    repository: str
    objective: str
    next_loop_priority: str = ""
    target: dict
    source: dict
    enabled: bool
    reason: str
    version: int


class ReleaseView(BaseModel):
    number: int
    feature: str
    released_at: datetime
    revision: str
    url: str
    pull_request: str


class ProgressView(BaseModel):
    project_id: UUID
    project_version: int
    enabled: bool
    phase: Literal["plan", "develop", "release", "stopped"]
    stage: str
    feature: str
    cycle_priority: str = ""
    next_loop_priority: str = ""
    cycle: int | None
    reason: str
    goal_status: str
    thread_id: str | None
    tokens: int
    services: dict[str, bool]
    working: bool
    releases: list[ReleaseView]


class Workspace:
    def __init__(self, repository):
        self.repository = repository

    def projects(self):
        return [ProjectView(**item) for item in self.repository.projects()]

    def project(self, identity):
        return ProjectView(**self.repository.project(str(identity)))

    def create_project(self, data, key):
        return ProjectView(**self.repository.save_project(data.model_dump(mode="json"), str(key)))

    def update_project(self, identity, data, key):
        return ProjectView(
            **self.repository.save_project(data.model_dump(mode="json"), str(key), str(identity))
        )

    def switch(self, identity, data, key):
        return ProjectView(**self.repository.switch(str(identity), data.model_dump(), str(key)))

    def set_next_loop_priority(self, identity, data, key):
        return ProjectView(
            **self.repository.set_next_loop_priority(str(identity), data.model_dump(), str(key))
        )

    def progress(self, identity):
        return self.repository.snapshot(str(identity))
