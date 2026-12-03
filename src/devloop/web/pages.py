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
    base.update(context)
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


def submit(request, form, model, action, destination, template, **context):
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
            values=form,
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
    return submit(
        request,
        form,
        c.ProjectInput,
        service.create_project,
        lambda p: f"/projects/{p.id}",
        "project_form.html",
        section="project",
    )


@router.get("/projects/{project_id}")
def project_page(project_id: UUID, request: Request, service: Service, folder: UUID | None = None):
    return render(
        request,
        "project.html",
        chats=service.chats(project_id, folder),
        selected_folder=folder,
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
        lambda f: f"/projects/{project_id}?folder={f.id}",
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
def loop_page(project_id: UUID, request: Request, service: Service, saved: bool = False):
    return render(
        request,
        "loop.html",
        values=service.loop(project_id).model_dump(),
        notice="Loop preferences saved. No run was started." if saved else "",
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
        **project_context(service, project_id),
    )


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
