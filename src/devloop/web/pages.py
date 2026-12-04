"""Server-rendered workspace forms; no business state is stored in the browser."""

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
from devloop.workflow import contracts as c
from devloop.workflow.changelog import ProjectChangelog
from devloop.workflow.templates import TEMPLATES, get_template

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
        if values.get("folder_id") == "":
            values["folder_id"] = None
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
    }
    if name == "project_form.html" and not context.get("project"):
        from devloop.web.sources import source_context

        base.update(source_context(request, context.get("values", {})))
    base.update(context)
    if context.get("project"):
        base["project_section"] = {
            "project.html": "overview",
            "conversations.html": "conversations",
            "chat.html": "conversations",
            "chat_form.html": "conversations",
            "folder_form.html": "conversations",
            "development.html": "development",
            "changelog.html": "changelog",
            "decisions.html": "decisions",
        }.get(name, "settings")
        base["project_settings_section"] = {
            "project_form.html": "general",
            "loop.html": "loop",
            "workflows.html": "fixtures",
            "run_form.html": "fixtures",
            "run.html": "fixtures",
        }.get(name)
    return templates.TemplateResponse(
        request=request, name=name, context=base, status_code=status_code
    )


def project_context(service, project_id):
    return {
        "project": service.project(project_id),
        "folders": service.folders(project_id),
        "sidebar_chats": service.chats(project_id)[:8],
        "section": "project",
    }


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
@router.get("/projects/{project_id}/conversations")
def project_page(project_id: UUID, request: Request, service: Service, folder: UUID | None = None):
    return render(
        request,
        "conversations.html"
        if folder or request.url.path.endswith("/conversations")
        else "project.html",
        chats=service.chats(project_id, folder),
        selected_folder=folder,
        changelog=ProjectChangelog(
            **request.app.state.development.changelog(str(project_id), limit=3)
        ),
        **project_context(service, project_id),
    )


@router.get("/projects/{project_id}/settings")
def project_settings(project_id: UUID, request: Request, service: Service, saved: bool = False):
    return render(
        request,
        "project_form.html",
        values=service.project(project_id).model_dump(),
        notice="Project saved." if saved else "",
        **project_context(service, project_id),
    )


@router.post("/projects/{project_id}/settings")
def update_project(project_id: UUID, request: Request, form: Submission, service: Service):
    return submit(
        request,
        form,
        c.ProjectUpdate,
        lambda data, key: service.update_project(project_id, data, key),
        lambda p: f"/projects/{p.id}/settings?saved=true",
        "project_form.html",
        **project_context(service, project_id),
    )


@router.get("/projects/{project_id}/folders/new")
def new_folder(project_id: UUID, request: Request, service: Service):
    return render(request, "folder_form.html", values={}, **project_context(service, project_id))


@router.post("/projects/{project_id}/folders/new")
def create_folder(project_id: UUID, request: Request, form: Submission, service: Service):
    return submit(
        request,
        form,
        c.FolderInput,
        lambda data, key: service.create_folder(project_id, data, key),
        lambda f: f"/projects/{project_id}/conversations?folder={f.id}",
        "folder_form.html",
        **project_context(service, project_id),
    )


@router.get("/projects/{project_id}/chats/new")
def new_chat(project_id: UUID, request: Request, service: Service, folder: UUID | None = None):
    service.chats(project_id, folder)  # Validate folder ownership even before submitting.
    return render(
        request, "chat.html", values={"folder_id": folder}, **project_context(service, project_id)
    )


@router.post("/projects/{project_id}/chats/new")
def create_chat(project_id: UUID, request: Request, form: Submission, service: Service):
    form["is_decision"] = form.get("is_decision") == "on"
    return submit(
        request,
        form,
        c.ChatInput,
        lambda data, key: service.create_chat(project_id, data, key),
        lambda chat: f"/chats/{chat.id}",
        "chat.html",
        **project_context(service, project_id),
    )


@router.get("/chats/{chat_id}")
def chat_page(chat_id: UUID, request: Request, service: Service):
    chat = service.chat(chat_id)
    return render(
        request,
        "chat.html",
        chat=chat,
        messages=service.messages(chat_id),
        values={},
        **project_context(service, chat.project_id),
    )


@router.post("/chats/{chat_id}/messages")
def create_message(chat_id: UUID, request: Request, form: Submission, service: Service):
    form["is_decision"] = form.get("is_decision") == "on"
    chat = service.chat(chat_id)
    return submit(
        request,
        form,
        c.MessageInput,
        lambda data, key: service.create_message(chat_id, data, key),
        lambda _: f"/chats/{chat_id}",
        "chat.html",
        chat=chat,
        messages=service.messages(chat_id),
        **project_context(service, chat.project_id),
    )


@router.get("/chats/{chat_id}/settings")
def chat_settings(chat_id: UUID, request: Request, service: Service):
    chat = service.chat(chat_id)
    return render(
        request,
        "chat_form.html",
        chat=chat,
        values=chat.model_dump(),
        **project_context(service, chat.project_id),
    )


@router.post("/chats/{chat_id}/settings")
def update_chat(chat_id: UUID, request: Request, form: Submission, service: Service):
    chat = service.chat(chat_id)
    return submit(
        request,
        form,
        c.ChatUpdate,
        lambda data, key: service.update_chat(chat_id, data, key),
        lambda _: f"/chats/{chat_id}",
        "chat_form.html",
        chat=chat,
        **project_context(service, chat.project_id),
    )


@router.get("/projects/{project_id}/loop")
def loop_page(
    project_id: UUID, request: Request, service: Service, saved: bool = False, template: str = ""
):
    values = service.loop(project_id).model_dump()
    notice = "Loop preferences saved. No run was started." if saved else ""
    if template:
        selected = get_template(template)
        values.update(template_id=selected.id, template_version=selected.version)
        notice = "Template selected for preview. Save to keep this choice."
    return render(
        request,
        "loop.html",
        values=values,
        workflow_templates=TEMPLATES,
        notice=notice,
        **project_context(service, project_id),
    )


@router.post("/projects/{project_id}/loop")
def save_loop(project_id: UUID, request: Request, form: Submission, service: Service):
    form["stop_on_failure"] = form.get("stop_on_failure") == "on"
    return submit(
        request,
        form,
        c.LoopInput,
        lambda data, key: service.save_loop(project_id, data, key),
        lambda _: f"/projects/{project_id}/loop?saved=true",
        "loop.html",
        workflow_templates=TEMPLATES,
        **project_context(service, project_id),
    )


@router.get("/workflow-templates")
def template_catalog(request: Request, service: Service, project_id: UUID | None = None):
    context = project_context(service, project_id) if project_id else {"section": "templates"}
    return render(request, "workflow_templates.html", workflow_templates=TEMPLATES, **context)


@router.get("/settings/profiles")
def settings_page(request: Request, service: Service, saved: bool = False):
    return render(
        request,
        "profiles.html",
        integrations=service.integrations(),
        section="settings",
        values={},
        notice="Profile saved. No connection has been made." if saved else "",
    )


@router.post("/settings/{kind}")
def save_integration(kind: c.Kind, request: Request, form: Submission, service: Service):
    values = {
        "_key": form.pop("_key"),
        "version": form.pop("version", 0),
        "kind": kind,
        "config": form,
    }
    return submit(
        request,
        values,
        c.IntegrationInput,
        service.save_integration,
        lambda _: f"/settings/profiles?saved=true#{kind}",
        "profiles.html",
        integrations=service.integrations(),
        section="settings",
        opened=kind,
    )


@router.get("/projects/{project_id}/decisions")
def decisions_page(project_id: UUID, request: Request, service: Service):
    return render(
        request,
        "decisions.html",
        values=service.decisions(project_id).model_dump(),
        **project_context(service, project_id),
    )


@router.post("/projects/{project_id}/decisions")
def decisions_save(project_id: UUID, request: Request, form: Submission, service: Service):
    return submit(
        request,
        form,
        c.DecisionsInput,
        lambda data, key: service.save_decisions(project_id, data, key),
        lambda _: f"/projects/{project_id}/decisions?saved=1",
        "decisions.html",
        **project_context(service, project_id),
    )
