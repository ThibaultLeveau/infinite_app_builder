"Server-rendered workspace forms; no business state is stored in the browser."

from pathlib import Path
from typing import Annotated
from urllib.parse import parse_qsl
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import TypeAdapter, ValidationError

from devloop import __version__
from devloop.storage.workspace import WorkspaceError
from devloop.web.api import Service
from devloop.workflow import projects as c

router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory=Path(__file__).parent / "templates")


async def read_form(request: Request) -> dict:
    if request.headers.get("content-type", "").split(";")[0] != "application/x-www-form-urlencoded":
        raise WorkspaceError("invalid_input", "Submit this form as URL-encoded fields.")
    try:
        pairs = parse_qsl(
            (await request.body()).decode(), keep_blank_values=True, max_num_fields=40
        )
        values = dict(pairs)
        if len(values) != len(pairs):
            raise ValueError("Duplicate fields")
        values.pop("_csrf", None)
        values["_key"] = UUID(values["_key"])
        return values
    except (ValueError, KeyError, UnicodeDecodeError):
        raise WorkspaceError(
            "invalid_input", "The form could not be read. Reload and try again."
        ) from None


Submission = Annotated[dict, Depends(read_form)]


def render(request, name, *, status_code=200, **context):
    service = request.app.state.workspace
    base = {
        "projects": service.projects(),
        "version": __version__,
        "revision": request.app.state.settings.revision,
        "csrf": request.state.csrf_token,
        "request_key": str(uuid4()),
        "switch_request_key": str(uuid4()),
        "priority_request_key": str(uuid4()),
    }
    if name == "project_form.html" and not context.get("project"):
        from devloop.web.sources import source_context

        base.update(source_context(request, context.get("values", {})))
    base.update(context)
    return templates.TemplateResponse(
        request=request, name=name, context=base, status_code=status_code
    )


def project_context(service, project_id):
    return {"project": service.project(project_id), "section": "project"}


def submit(
    request, form, model, action, destination, template, *, preserved_values=None, **context
):
    key = form.pop("_key")
    try:
        data = TypeAdapter(model).validate_python(form)
        result = action(data, key)
        return RedirectResponse(destination(result), status_code=303)
    except (ValidationError, WorkspaceError) as error:
        if isinstance(error, ValidationError):
            details = error.errors(include_input=False, include_url=False)
            message = "; ".join(
                f"{' / '.join(str(p) for p in item['loc'])}: {item['msg']}" for item in details
            )
            status = 422
        else:
            message, status = error.message, 409 if "conflict" in error.code else 422
        return render(
            request,
            template,
            status_code=status,
            values=preserved_values if preserved_values is not None else form,
            error=message,
            request_key=str(key),
            **context,
        )


@router.get("/")
def home(request: Request):
    return render(request, "index.html")


@router.get("/projects/new")
def new_project(request: Request):
    return render(request, "project_form.html", values={}, section="project")


@router.post("/projects/new")
def create_project(request: Request, form: Submission, service: Service):
    from devloop.workflow.sources import SourceInput

    intent = form.pop("intent", "create_project")
    source_values = dict(form)
    if intent != "create_project":
        try:
            if intent != "refresh":
                inputs = {"action": intent}
                if intent in ("directories", "path", "parent"):
                    inputs["action"] = "directories"
                    inputs["path"] = (
                        form.get("browse_path", "")
                        if intent == "path"
                        else form.get("directory", "")
                    )
                    if intent == "parent":
                        previous = request.app.state.sources.job(UUID(form.get("ssh_job_id", "")))
                        inputs["path"] = previous.result.get("details", {}).get("parent")
                        if previous.kind != "ssh" or not inputs["path"]:
                            raise WorkspaceError("invalid_path", "No parent folder is available.")
                elif intent == "create_repository":
                    inputs.update(
                        name=form.get("repository_name", ""),
                        visibility=form.get("visibility", "private"),
                    )
                job = request.app.state.sources.request(SourceInput(**inputs), form["_key"])
                source_values[f"{job.kind}_job_id"] = str(job.id)
            return render(request, "project_form.html", values=source_values, section="project")
        except (ValueError, WorkspaceError) as error:
            return render(
                request,
                "project_form.html",
                status_code=422,
                values=source_values,
                error=error.message
                if isinstance(error, WorkspaceError)
                else "Check the source fields and try again.",
                section="project",
            )
    target_form(form)
    for key in ("repository_name", "visibility", "repo_query", "browse_path"):
        form.pop(key, None)
    return submit(
        request,
        form,
        c.ProjectCreate,
        service.create_project,
        lambda p: f"/projects/{p.id}",
        "project_form.html",
        preserved_values=source_values,
        section="project",
    )


@router.get("/projects/{project_id}")
def project_page(
    project_id: UUID, request: Request, service: Service, priority_saved: bool = False
):
    return render(
        request,
        "project.html",
        progress=service.progress(project_id),
        notice="Priorité enregistrée." if priority_saved else "",
        **project_context(service, project_id),
    )


@router.get("/projects/{project_id}/progress")
def project_progress(project_id: UUID, request: Request, service: Service):
    return render(
        request,
        "progress.html",
        progress=service.progress(project_id),
        **project_context(service, project_id),
    )


@router.post("/projects/{project_id}/switch")
def switch(project_id: UUID, request: Request, form: Submission, service: Service):
    return submit(
        request,
        form,
        c.Switch,
        lambda data, key: service.switch(project_id, data, key),
        lambda p: f"/projects/{p.id}",
        "project.html",
        progress=service.progress(project_id),
        **project_context(service, project_id),
    )


@router.get("/projects/{project_id}/settings")
def project_settings(project_id: UUID, request: Request, service: Service, saved: bool = False):
    project = service.project(project_id)
    return render(
        request,
        "project_form.html",
        values={**project.model_dump(), **project.target},
        notice="Enregistré." if saved else "",
        **project_context(service, project_id),
    )


@router.post("/projects/{project_id}/next-loop-priority")
def next_loop_priority(project_id: UUID, request: Request, form: Submission, service: Service):
    return submit(
        request,
        form,
        c.NextLoopPriority,
        lambda data, key: service.set_next_loop_priority(project_id, data, key),
        lambda p: f"/projects/{p.id}?priority_saved=true",
        "project.html",
        priority_request_key=str(form["_key"]),
        priority_values=dict(form),
        progress=service.progress(project_id),
        **project_context(service, project_id),
    )


@router.post("/projects/{project_id}/settings")
def update_project(project_id: UUID, request: Request, form: Submission, service: Service):
    values = dict(form)
    target_form(form)
    return submit(
        request,
        form,
        c.ProjectUpdate,
        lambda data, key: service.update_project(project_id, data, key),
        lambda p: f"/projects/{p.id}/settings?saved=true",
        "project_form.html",
        preserved_values=values,
        **project_context(service, project_id),
    )


def target_form(form):
    form["target"] = {key: form.pop(key, "") for key in ("port", "public_url", "proxy_socket")}
