"""Versioned workspace API; HTML calls the same application service."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, Security
from fastapi.responses import PlainTextResponse
from fastapi.security import APIKeyHeader

from devloop.storage.workspace import WorkspaceError
from devloop.workflow import contracts as c
from devloop.workflow.templates import TEMPLATES, WorkflowTemplate, get_template
from devloop.workflow.workspace import Workspace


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
    description=(
        "Operator API key. The public domain also requires its existing Basic-auth gate. "
        "Browser requests instead use the verified proxy identity and CSRF token."
    ),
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


@router.get(
    "/workflow-templates", response_model=list[WorkflowTemplate], tags=["Workflow templates"]
)
def workflow_templates():
    """Versioned recipes and role briefs. These templates cannot execute yet."""
    return TEMPLATES


@router.get(
    "/workflow-templates/{template_id}",
    response_model=WorkflowTemplate,
    tags=["Workflow templates"],
)
def workflow_template(template_id: str):
    return get_template(template_id)


@router.get("/projects", response_model=list[c.Project], tags=["Projects"])
def projects(service: Service):
    return service.projects()


@router.post("/projects", response_model=c.Project, status_code=201, tags=["Projects"])
def create_project(data: c.ProjectCreate, key: RequestKey, service: Service):
    return service.create_project(data, key)


@router.get("/projects/{project_id}", response_model=c.Project, tags=["Projects"])
def project(project_id: UUID, service: Service):
    return service.project(project_id)


@router.patch("/projects/{project_id}", response_model=c.Project, tags=["Projects"])
def update_project(project_id: UUID, data: c.ProjectUpdate, key: RequestKey, service: Service):
    return service.update_project(project_id, data, key)


@router.get("/projects/{project_id}/folders", response_model=list[c.Folder], tags=["Folders"])
def folders(project_id: UUID, service: Service):
    return service.folders(project_id)


@router.post(
    "/projects/{project_id}/folders", response_model=c.Folder, status_code=201, tags=["Folders"]
)
def create_folder(project_id: UUID, data: c.FolderInput, key: RequestKey, service: Service):
    return service.create_folder(project_id, data, key)


@router.get("/projects/{project_id}/chats", response_model=list[c.Chat], tags=["Chats"])
def chats(project_id: UUID, service: Service, folder_id: UUID | None = None):
    return service.chats(project_id, folder_id)


@router.post("/projects/{project_id}/chats", response_model=c.Chat, status_code=201, tags=["Chats"])
def create_chat(project_id: UUID, data: c.ChatInput, key: RequestKey, service: Service):
    return service.create_chat(project_id, data, key)


@router.get("/chats/{chat_id}", response_model=c.Chat, tags=["Chats"])
def chat(chat_id: UUID, service: Service):
    return service.chat(chat_id)


@router.patch("/chats/{chat_id}", response_model=c.Chat, tags=["Chats"])
def update_chat(chat_id: UUID, data: c.ChatUpdate, key: RequestKey, service: Service):
    return service.update_chat(chat_id, data, key)


@router.get("/chats/{chat_id}/messages", response_model=list[c.Message], tags=["Chats"])
def messages(chat_id: UUID, service: Service):
    return service.messages(chat_id)


@router.post("/chats/{chat_id}/messages", response_model=c.Message, status_code=201, tags=["Chats"])
def create_message(chat_id: UUID, data: c.MessageInput, key: RequestKey, service: Service):
    return service.create_message(chat_id, data, key)


@router.get("/projects/{project_id}/loop", response_model=c.LoopSettings, tags=["Loop settings"])
def loop(project_id: UUID, service: Service):
    return service.loop(project_id)


@router.put("/projects/{project_id}/loop", response_model=c.LoopSettings, tags=["Loop settings"])
def save_loop(project_id: UUID, data: c.LoopInput, key: RequestKey, service: Service):
    """Save configuration only. No scheduling or execution is enabled."""
    return service.save_loop(project_id, data, key)


@router.get("/integrations", response_model=list[c.Integration], tags=["Integrations"])
def integrations(service: Service):
    return service.integrations()


@router.put("/integrations/{kind}", response_model=c.Integration, tags=["Integrations"])
def save_integration(kind: c.Kind, data: c.IntegrationInput, key: RequestKey, service: Service):
    """Save a profile containing credential references, never credential values."""
    if kind != data.kind:
        raise WorkspaceError("invalid_input", "The profile kind must match its URL.")
    return service.save_integration(data, key)


@router.get(
    "/projects/{project_id}/decisions", response_model=c.DecisionsView, tags=["Project decisions"]
)
def decisions(project_id: UUID, service: Service):
    """Current operator document and revision. Latest operator requests override analysis."""
    return service.decisions(project_id)


@router.put(
    "/projects/{project_id}/decisions", response_model=c.DecisionsView, tags=["Project decisions"]
)
def save_decisions(project_id: UUID, data: c.DecisionsInput, key: RequestKey, service: Service):
    """Replace/consolidate the current document; prior revisions remain in PostgreSQL."""
    return service.save_decisions(project_id, data, key)


@router.get(
    "/projects/{project_id}/decisions.md",
    response_class=PlainTextResponse,
    tags=["Project decisions"],
)
def decisions_file(project_id: UUID, service: Service):
    """Download the authoritative Markdown included in the next verified target release."""
    return PlainTextResponse(
        service.decisions(project_id).markdown,
        headers={"Content-Disposition": 'attachment; filename="DECISIONS.md"'},
    )
