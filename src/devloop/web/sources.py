"""Versioned source discovery and progressive project form support."""

from uuid import UUID

from fastapi import APIRouter, Depends, Request

from devloop.storage.workspace import WorkspaceError
from devloop.web.api import RequestKey, describe_security
from devloop.workflow.sources import SourceInput, SourceJob

router = APIRouter(dependencies=[Depends(describe_security)])


@router.post(
    "/api/v1/project-sources", response_model=SourceJob, status_code=202, tags=["Projects"]
)
def request_source(request: Request, data: SourceInput, key: RequestKey):
    """Queue folder/repository discovery or explicit creation. Poll the returned job ID."""
    return request.app.state.sources.request(data, key)


@router.get("/api/v1/project-sources/{identity}", response_model=SourceJob, tags=["Projects"])
def source_job(identity: UUID, request: Request):
    return request.app.state.sources.job(identity)


def source_context(request, values):
    connections = {c.kind: c for c in request.app.state.connections.snapshot().connections}
    ready = all(connections[k].status == "connected" for k in ("github", "ssh"))
    jobs = {}
    for kind in ("github", "ssh"):
        identity = values.get(f"{kind}_job_id")
        if identity:
            try:
                job = request.app.state.sources.job(UUID(str(identity)))
                if job.kind == kind:
                    jobs[kind] = job
            except (ValueError, WorkspaceError):
                pass
    return {"source_connections": connections, "sources_ready": ready, "source_jobs": jobs}
