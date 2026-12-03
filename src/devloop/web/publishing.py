"""Review and explicitly publish issues or text changes through the trusted publisher."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from pydantic import ValidationError

from devloop.storage.workspace import WorkspaceError
from devloop.web.api import RequestKey, describe_security
from devloop.web.pages import Submission, render
from devloop.workflow.publishing_contracts import (
    PublicationAction,
    PublicationInput,
    PublicationView,
)

router = APIRouter(dependencies=[Depends(describe_security)])


def service(request: Request):
    return request.app.state.publishing


Service = Annotated[object, Depends(service)]


@router.get(
    "/api/v1/github/publications", response_model=list[PublicationView], tags=["GitHub publishing"]
)
def listing(publishing: Service):
    """The latest 100 reviewed requests and their actual publication state."""
    return publishing.listing()


@router.post(
    "/api/v1/github/publications",
    response_model=PublicationView,
    status_code=201,
    tags=["GitHub publishing"],
)
def prepare(data: PublicationInput, key: RequestKey, publishing: Service):
    """Save a draft for review. This does not write to GitHub."""
    return publishing.prepare(data, key)


@router.get(
    "/api/v1/github/publications/{identity}",
    response_model=PublicationView,
    tags=["GitHub publishing"],
)
def get(identity: UUID, publishing: Service):
    return publishing.get(identity)


@router.post(
    "/api/v1/github/publications/{identity}/actions",
    response_model=PublicationView,
    status_code=202,
    tags=["GitHub publishing"],
)
def action(identity: UUID, data: PublicationAction, key: RequestKey, publishing: Service):
    """Publish the saved draft, or reconcile an interrupted operation. Poll its status."""
    return publishing.enqueue(identity, data, key)


def connection(request):
    return next(
        c for c in request.app.state.connections.snapshot().connections if c.kind == "github"
    )


@router.get("/github", include_in_schema=False)
def home(request: Request, publishing: Service):
    return render(
        request,
        "publishing.html",
        section="settings",
        publications=publishing.listing(),
        connection=connection(request),
    )


@router.get("/github/new", include_in_schema=False)
def new(request: Request, kind: str = "issue"):
    if kind not in ("issue", "pull_request"):
        raise WorkspaceError("invalid_input", "Choose an issue or a draft pull request.")
    return render(
        request,
        "publication_form.html",
        section="settings",
        kind=kind,
        values={},
        connection=connection(request),
    )


@router.post("/github/new", include_in_schema=False)
def save(request: Request, form: Submission, publishing: Service):
    key = form.pop("_key")
    original = dict(form)
    try:
        if form.get("kind") == "pull_request":
            form["files"] = [{"path": form.pop("path", ""), "content": form.pop("content", "")}]
        draft = publishing.prepare(PublicationInput(**form), key)
        return RedirectResponse(f"/github/{draft.id}", status_code=303)
    except (ValidationError, WorkspaceError) as error:
        message = (
            error.message
            if isinstance(error, WorkspaceError)
            else (
                "Check the title, file path and content limits. "
                "Workflow files and parent paths are not supported."
            )
        )
        return render(
            request,
            "publication_form.html",
            status_code=422,
            section="settings",
            values=original,
            kind=original.get("kind", "issue"),
            connection=connection(request),
            error=message,
        )


@router.get("/github/{identity}", include_in_schema=False)
def detail(identity: UUID, request: Request, publishing: Service):
    return render(
        request, "publication.html", section="settings", publication=publishing.get(identity)
    )


@router.post("/github/{identity}", include_in_schema=False)
def confirm(identity: UUID, request: Request, form: Submission, publishing: Service):
    key = form.pop("_key")
    try:
        publishing.enqueue(identity, PublicationAction(**form), key)
        return RedirectResponse(f"/github/{identity}", status_code=303)
    except (ValidationError, WorkspaceError) as error:
        return render(
            request,
            "publication.html",
            status_code=422,
            section="settings",
            publication=publishing.get(identity),
            error=error.message
            if isinstance(error, WorkspaceError)
            else "Reload this request and try again.",
        )
