"""Versioned workspace API; HTML calls the same application service."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, Security
from fastapi.security import APIKeyHeader

from devloop.workflow import contracts as c
from devloop.workflow.projects import (
    NextLoopPriority,
    ProgressView,
    ProjectCreate,
    ProjectUpdate,
    ProjectView,
    Switch,
    Workspace,
)


def get_workspace(request: Request) -> Workspace:
    return request.app.state.workspace


Service = Annotated[Workspace, Depends(get_workspace)]
RequestKey = Annotated[
    UUID,
    Header(
        alias="Idempotency-Key",
        description="New UUID per action; reuse only for identical retries.",
    ),
]
operator_key = APIKeyHeader(
    name="X-DevLoop-Api-Key",
    auto_error=False,
    description="Operator API key. The public domain also requires its "
    "existing Basic-auth gate. Browser requests instead use the "
    "verified proxy identity and CSRF token.",
)


def describe_security(key: Annotated[str | None, Security(operator_key)]):
    # Authentication is enforced by OperatorAccess on every workspace entry point.
    return key


router = APIRouter(
    prefix="/api/v1",
    dependencies=[Depends(describe_security)],
    responses={
        401: {"model": c.ErrorResponse, "description": "Operator access required"},
        403: {"model": c.ErrorResponse, "description": "Origin or CSRF token invalid"},
        404: {"model": c.ErrorResponse, "description": "Item not found"},
        409: {"model": c.ErrorResponse, "description": "Name, version or idempotency conflict"},
        411: {"model": c.ErrorResponse, "description": "Content-Length required"},
        413: {"description": "Request body exceeds 64 KiB"},
        422: {"model": c.ErrorResponse, "description": "Input validation failed"},
        503: {"model": c.ErrorResponse, "description": "Database unavailable"},
    },
)


@router.get("/projects", response_model=list[ProjectView], tags=["Projects"])
def projects(service: Service):
    return service.projects()


@router.post("/projects", response_model=ProjectView, status_code=201, tags=["Projects"])
def create_project(data: ProjectCreate, key: RequestKey, service: Service):
    return service.create_project(data, key)


@router.get("/projects/{project_id}", response_model=ProjectView, tags=["Projects"])
def project(project_id: UUID, service: Service):
    return service.project(project_id)


@router.patch("/projects/{project_id}", response_model=ProjectView, tags=["Projects"])
def update_project(project_id: UUID, data: ProjectUpdate, key: RequestKey, service: Service):
    return service.update_project(project_id, data, key)


@router.put("/projects/{project_id}/switch", response_model=ProjectView, tags=["Loop"])
def switch_project(project_id: UUID, data: Switch, key: RequestKey, service: Service):
    "Set desired state explicitly. Start resumes saved work; Stop fences and cancels execution."
    return service.switch(project_id, data, key)


@router.get("/projects/{project_id}/progress", response_model=ProgressView, tags=["Loop"])
def progress(project_id: UUID, service: Service):
    "Current feature, actual execution state, cumulative usage and verified releases."
    return service.progress(project_id)


@router.put("/projects/{project_id}/next-loop-priority", response_model=ProjectView, tags=["Loop"])
def next_loop_priority(project_id: UUID, data: NextLoopPriority, key: RequestKey, service: Service):
    """Set or replace the next new cycle's priority. Empty text clears it; never starts work."""
    return service.set_next_loop_priority(project_id, data, key)
