"""Guided setup and matching versioned contracts; all external work is queued."""

import re
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from pydantic import ValidationError

from devloop.storage.workspace import WorkspaceError
from devloop.web.api import RequestKey, describe_security
from devloop.web.pages import Submission, render
from devloop.workflow import connections_contracts as c
from devloop.workflow.contracts import Kind, SSHConfig

router = APIRouter(dependencies=[Depends(describe_security)])
NAMES = {"github": "GitHub", "codex": "Codex", "ssh": "Remote SSH"}


def service(request: Request):
    return request.app.state.connections


Service = Annotated[object, Depends(service)]


@router.get("/api/v1/connections", response_model=c.ConnectionsView, tags=["Connections"])
def snapshot(connection_service: Service):
    return connection_service.snapshot()


@router.get(
    "/api/v1/connections/{kind}/challenge", response_model=c.SetupChallenge, tags=["Connections"]
)
def challenge(kind: Kind, connection_service: Service):
    """Authenticated, expiring sign-in instructions. Never store this response in logs or caches."""
    return connection_service.challenge(kind)


@router.post(
    "/api/v1/connections/{kind}/actions",
    response_model=c.ConnectionReceipt,
    status_code=202,
    tags=["Connections"],
)
def action(kind: Kind, data: c.ConnectionInput, key: RequestKey, connection_service: Service):
    """Queue an explicit operation. Poll /connections for verified results; 202 is not success."""
    return connection_service.request(kind, data, key)


def context(connection_service, kind=None):
    snapshot = connection_service.snapshot()
    result = {"setup": snapshot, "section": "settings", "names": NAMES}
    if kind:
        connection = next(c for c in snapshot.connections if c.kind == kind)
        result.update(
            connection=connection,
            kind=kind,
            challenge=connection_service.challenge(kind),
            values=connection.config,
            ssh_defaults=SSHConfig(base_path="/srv/workspaces").model_dump(),
        )
    return result


@router.get("/settings", include_in_schema=False)
def overview(request: Request, connection_service: Service):
    return render(request, "settings.html", **context(connection_service))


@router.get("/settings/connect/{kind}", include_in_schema=False)
def step(kind: Kind, request: Request, connection_service: Service):
    return render(request, "connection.html", **context(connection_service, kind))


@router.get("/settings/connect/github/return", include_in_schema=False)
def github_return(request: Request, connection_service: Service, code: str = "", state: str = ""):
    if not all(re.fullmatch(r"[A-Za-z0-9_-]{10,128}", v) for v in (code, state)):
        raise WorkspaceError(
            "invalid_input",
            "GitHub setup was cancelled or the return link is incomplete. Start again.",
        )
    return render(
        request,
        "github_return.html",
        code=code,
        state=state,
        **context(connection_service, "github"),
    )


@router.post("/settings/connect/{kind}", include_in_schema=False)
def submit(kind: Kind, request: Request, form: Submission, connection_service: Service):
    key = form.pop("_key")
    values = dict(form)
    try:
        if kind == "ssh" and form.get("action") in ("start", "verify"):
            form = {"action": form.pop("action"), "version": form.pop("version"), "ssh": form}
        data = c.ConnectionInput(**form)
        connection_service.request(kind, data, key)
        return RedirectResponse(f"/settings/connect/{kind}", status_code=303)
    except (ValidationError, WorkspaceError) as error:
        base = context(connection_service, kind)
        base["values"] = {k: v for k, v in values.items() if k not in ("code", "state")}
        message = (
            error.message
            if isinstance(error, WorkspaceError)
            else {
                "host": "Enter a hostname or IP address, without https:// or spaces.",
                "username": "Enter a valid SSH account name, for example deploy.",
                "base_path": "Use an absolute workspace directory without parent traversal.",
                "host_fingerprint": "Paste only the SHA256: fingerprint from your server console.",
                "port": "Use an SSH port between 1 and 65535.",
                "owner": "Enter the GitHub organization name, without a URL.",
            }.get(
                str(error.errors(include_input=False)[0]["loc"][-1]),
                "Check the setup fields and try again.",
            )
        )
        return render(request, "connection.html", status_code=422, error=message, **base)
