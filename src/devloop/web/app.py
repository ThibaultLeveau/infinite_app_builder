"""Workspace HTTP application; the separate worker remains inert."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from devloop import __version__
from devloop.settings import Settings
from devloop.storage.connections import ConnectionRepository
from devloop.storage.database import database_ready, make_engine
from devloop.storage.development import DevelopmentRepository
from devloop.storage.publishing import PublicationRepository
from devloop.storage.runs import RunRepository
from devloop.storage.workspace import WorkspaceError, WorkspaceRepository
from devloop.web import api, connections, development, pages, publishing, sources, workflows
from devloop.web.security import MAX_BODY_BYTES, OperatorAccess
from devloop.workflow.connections import Connections
from devloop.workflow.publishing import Publishing
from devloop.workflow.runs import Workflows
from devloop.workflow.sources import Sources
from devloop.workflow.workspace import Workspace

WEB_ROOT = Path(__file__).parent


class PlatformStatus(BaseModel):
    name: str = "DevLoop"
    phase: Literal["workflows"] = "workflows"
    mode: Literal["demo"] = "demo"
    scheduling_enabled: bool = True
    execution_enabled: bool = True
    execution_scope: Literal["fixture_and_static_targets"] = "fixture_and_static_targets"
    live_execution_enabled: bool = True
    live_connections_enabled: bool = True
    operator_github_publishing_enabled: bool = True
    version: str = __version__
    revision: str


class Health(BaseModel):
    status: Literal["ok", "ready", "unavailable"]
    revision: str


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    engine = make_engine(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        engine.dispose()

    app = FastAPI(
        title="DevLoop workspace API",
        version=__version__,
        description=(
            "Projects, folders, saved chats, integration profiles and loop settings. "
            "Bounded fixture workflows with deterministic agents and isolated checks. "
            "Real provider connections and operator-reviewed GitHub publishing; "
            "Explicitly configured static application development through bounded live cycles. "
            "Mutations require operator access, "
            "CSRF protection (or an operator API key), and an Idempotency-Key UUID."
        ),
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
        max_body_size=MAX_BODY_BYTES,
    )
    app.state.publishing = Publishing(PublicationRepository(engine))
    app.state.development = DevelopmentRepository(engine)
    app.state.settings = settings
    app.state.engine = engine
    app.state.workspace = Workspace(WorkspaceRepository(engine))
    app.state.workflows = Workflows(RunRepository(engine))
    app.state.connections = Connections(ConnectionRepository(engine))
    app.state.sources = Sources(ConnectionRepository(engine))
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.host_names)
    access = OperatorAccess(settings)
    app.middleware("http")(access.dispatch)

    @app.middleware("http")
    async def response_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin"
        response.headers["X-Robots-Tag"] = "noindex, nofollow, noarchive"
        response.headers["Cache-Control"] = "no-store"
        return response

    def problem(request: Request, code: str, message: str, status: int):
        if request.url.path.startswith("/api/"):
            return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)
        return pages.templates.TemplateResponse(
            request=request,
            name="error.html",
            status_code=status,
            context={
                "error": message,
                "status": status,
                "version": __version__,
                "revision": settings.revision,
                "projects": [],
            },
        )

    @app.exception_handler(WorkspaceError)
    async def workspace_error(request: Request, error: WorkspaceError):
        status = (
            503
            if error.code == "unavailable"
            else 404
            if error.code == "not_found"
            else 409
            if "conflict" in error.code
            else 422
        )
        return problem(request, error.code, error.message, status)

    @app.exception_handler(SQLAlchemyError)
    async def database_error(request: Request, _error: SQLAlchemyError):
        return problem(
            request,
            "unavailable",
            "Your workspace is temporarily unavailable. Please try again shortly.",
            503,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, _error: RequestValidationError):
        return problem(
            request,
            "invalid_input",
            "Check the request fields, identifiers and Idempotency-Key.",
            422,
        )

    app.include_router(api.router)
    app.include_router(pages.router)
    app.include_router(workflows.router)
    app.include_router(connections.router)
    app.include_router(publishing.router)
    app.include_router(development.router)
    app.include_router(sources.router)

    @app.get("/health/live", response_model=Health, tags=["Health"])
    def live():
        return Health(status="ok", revision=settings.revision)

    @app.get(
        "/health/ready",
        response_model=Health,
        responses={503: {"model": Health, "description": "Database or schema unavailable"}},
        tags=["Health"],
    )
    def ready(response: Response):
        is_ready = database_ready(engine)
        response.status_code = 200 if is_ready else 503
        return Health(status="ready" if is_ready else "unavailable", revision=settings.revision)

    @app.get("/api/v1/status", response_model=PlatformStatus, tags=["Platform"])
    def status():
        return PlatformStatus(revision=settings.revision)

    app.mount("/static", StaticFiles(directory=WEB_ROOT / "static"), name="static")
    app.mount(
        "/documentation",
        StaticFiles(directory=settings.docs_dir, html=True, check_dir=False),
        name="documentation",
    )
    return app
