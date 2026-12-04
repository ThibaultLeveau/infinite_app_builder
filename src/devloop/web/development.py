"""Authenticated live-loop controls; HTTP only validates and saves durable intent."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import RedirectResponse
from pydantic import ValidationError

from devloop.storage.workspace import WorkspaceError
from devloop.web.api import RequestKey, describe_security
from devloop.web.development_graph import development_graph
from devloop.web.pages import Submission, project_context, render
from devloop.workflow.changelog import ProjectChangelog
from devloop.workflow.development_contracts import (
    DEFAULT_CYCLE_TOKENS,
    MAX_CYCLE_TOKENS,
    DevelopmentAction,
    DevelopmentConfig,
    DevelopmentLoopView,
    DevelopmentSnapshot,
)

router = APIRouter(dependencies=[Depends(describe_security)])
REASONING_EFFORTS = {
    "low": "Low",
    "medium": "Medium",
    "high": "High",
    "xhigh": "Extra high",
    "max": "Maximum",
}


@router.get(
    "/api/v1/projects/{project_id}/changelog",
    response_model=ProjectChangelog,
    tags=["Application development"],
)
def changelog(
    project_id: UUID,
    request: Request,
    limit: int = Query(default=20, ge=1, le=50),
    before: int | None = Query(default=None, ge=1),
):
    """Verified deployments, newest first; pass next_before as before for older entries."""
    return request.app.state.development.changelog(str(project_id), limit=limit, before=before)


@router.get("/projects/{project_id}/changelog", include_in_schema=False)
def changelog_page(
    project_id: UUID,
    request: Request,
    before: int | None = Query(default=None, ge=1),
):
    return render(
        request,
        "changelog.html",
        **project_context(request.app.state.workspace, project_id),
        changelog=ProjectChangelog(**changelog(project_id, request, limit=20, before=before)),
        before=before,
        project_section="changelog",
    )


@router.get(
    "/api/v1/projects/{project_id}/development",
    response_model=DevelopmentSnapshot,
    tags=["Application development"],
)
def snapshot(project_id: UUID, request: Request):
    """Saved configuration and latest 30 cycles with bounded stage evidence; no provider calls."""
    return request.app.state.development.snapshot(str(project_id))


@router.put(
    "/api/v1/projects/{project_id}/development",
    response_model=DevelopmentLoopView,
    tags=["Application development"],
)
def configure(project_id: UUID, data: DevelopmentConfig, key: RequestKey, request: Request):
    """Save a static deployment target while stopped. Saving never starts execution."""
    return request.app.state.development.save_config(str(project_id), data.model_dump(), str(key))


@router.post(
    "/api/v1/projects/{project_id}/development/actions",
    response_model=DevelopmentLoopView,
    status_code=202,
    tags=["Application development"],
)
def action(project_id: UUID, data: DevelopmentAction, key: RequestKey, request: Request):
    """Explicitly start, pause, resume, stop or reconcile. Work runs in separate services."""
    return request.app.state.development.action(str(project_id), data.model_dump(), str(key))


def context(request, project_id, cycle_number=None):
    saved = DevelopmentSnapshot(**request.app.state.development.snapshot(str(project_id)))
    if cycle_number and not any(c.number == cycle_number for c in saved.cycles):
        raise WorkspaceError("not_found", "This cycle is outside the available history.")
    return {
        **project_context(request.app.state.workspace, project_id),
        "snapshot": saved,
        "graph": development_graph(saved, cycle_number or None),
        "preferences": request.app.state.workspace.loop(project_id),
        "max_cycle_tokens": MAX_CYCLE_TOKENS,
        "reasoning_efforts": REASONING_EFFORTS,
    }


@router.get("/projects/{project_id}/development", include_in_schema=False)
def page(project_id: UUID, request: Request, cycle: int | None = Query(default=None, ge=0)):
    values = context(request, project_id, cycle)
    loop = values["snapshot"].loop
    config = (
        {
            "reasoning_effort": "xhigh",
            **loop.config,
            "parallel_developers": loop.effective_parallel_developers,
            "version": loop.version,
        }
        if loop
        else {
            "port": 18930,
            "version": 0,
            "max_tokens": DEFAULT_CYCLE_TOKENS,
            "reasoning_effort": "xhigh",
            "max_model_calls": 20,
            "cycle_delay_seconds": 0,
            "parallel_developers": 1,
            "idle_minutes": 30,
        }
    )
    return render(request, "development.html", **values, values=config)


@router.get("/projects/{project_id}/development/progress", include_in_schema=False)
def progress(project_id: UUID, request: Request, cycle: int | None = Query(default=None, ge=0)):
    return render(request, "development_progress.html", **context(request, project_id, cycle))


@router.post("/projects/{project_id}/development", include_in_schema=False)
def save(project_id: UUID, request: Request, form: Submission):
    key = form.pop("_key")
    try:
        data = {**form}
        if data.get("codex_timeout_minutes") == "":
            data["codex_timeout_minutes"] = None
        configure(project_id, DevelopmentConfig(**data), key, request)
        return RedirectResponse(f"/projects/{project_id}/development?saved=1", status_code=303)
    except (ValidationError, WorkspaceError) as error:
        return render(
            request,
            "development.html",
            status_code=422,
            **context(request, project_id),
            values=form,
            error=error.message
            if isinstance(error, WorkspaceError)
            else "Check the target path, HTTPS origin, port, Codex timeout and cycle limits.",
        )


@router.post("/projects/{project_id}/development/actions", include_in_schema=False)
def control(project_id: UUID, request: Request, form: Submission):
    key = form.pop("_key")
    try:
        action(project_id, DevelopmentAction(**form), key, request)
        return RedirectResponse(f"/projects/{project_id}/development", status_code=303)
    except (ValidationError, WorkspaceError) as error:
        values = context(request, project_id)
        loop = values["snapshot"].loop
        return render(
            request,
            "development.html",
            status_code=422,
            **values,
            values={
                **loop.config,
                "parallel_developers": loop.effective_parallel_developers,
                "version": loop.version,
            }
            if loop
            else {},
            error=error.message
            if isinstance(error, WorkspaceError)
            else "Reload the current loop state before sending a control.",
        )
