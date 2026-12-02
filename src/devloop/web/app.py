"""Read-only foundation HTTP application."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Request, Response
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

from devloop import __version__
from devloop.settings import Settings
from devloop.storage.database import database_ready, make_engine

WEB_ROOT = Path(__file__).parent


class PlatformStatus(BaseModel):
    name: str = "DevLoop"
    phase: Literal["foundation"] = "foundation"
    mode: Literal["demo"] = "demo"
    scheduling_enabled: bool = False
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
        title="DevLoop foundation API",
        version=__version__,
        description="Read-only foundation. Objective workflows are planned for milestone 1.",
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.engine = engine
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.host_names)
    templates = Jinja2Templates(directory=WEB_ROOT / "templates")

    @app.middleware("http")
    async def response_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["X-Robots-Tag"] = "noindex, nofollow, noarchive"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def home(request: Request):
        return templates.TemplateResponse(
            request=request,
            name="index.html",
            context={"version": __version__, "revision": settings.revision},
        )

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
