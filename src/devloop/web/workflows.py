"""Workflow HTTP translation and server-rendered controls."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request

from devloop.web.api import RequestKey, Service
from devloop.web.api import router as api
from devloop.web.pages import Submission, project_context, render, submit
from devloop.workflow import runs_contracts as c
from devloop.workflow.runs import Workflows

router = APIRouter(include_in_schema=False)


def get_workflows(request: Request) -> Workflows:
    return request.app.state.workflows


Flows = Annotated[Workflows, Depends(get_workflows)]


@api.get("/projects/{project_id}/runs", response_model=list[c.RunView], tags=["Workflows"])
def runs(project_id: UUID, flows: Flows):
    """The latest 100 runs, newest first. Historical runs remain addressable by ID."""
    return flows.runs(project_id)


@api.post(
    "/projects/{project_id}/runs", response_model=c.RunView, status_code=201, tags=["Workflows"]
)
def create_run(project_id: UUID, data: c.RunInput, key: RequestKey, flows: Flows):
    """Explicitly queue the bundled fixture. No live target or GitHub write is enabled."""
    return flows.create(project_id, data, key)


@api.get("/runs/{run_id}", response_model=c.Snapshot, tags=["Workflows"])
def snapshot(run_id: UUID, flows: Flows, after: Annotated[int, Query(ge=0)] = 0):
    """Consistent graph snapshot plus up to 200 ordered events after a durable cursor."""
    return flows.snapshot(run_id, after)


@api.post("/runs/{run_id}/control", response_model=c.RunView, tags=["Workflows"])
def control(run_id: UUID, data: c.ControlInput, key: RequestKey, flows: Flows):
    return flows.control(run_id, data, key)


@api.get("/workflows/capacity", response_model=c.CapacityView, tags=["Workflows"])
def capacity(flows: Flows):
    return flows.capacity()


@api.put("/workflows/capacity", response_model=c.CapacityView, tags=["Workflows"])
def save_capacity(data: c.CapacityInput, key: RequestKey, flows: Flows):
    """Changing the limit affects future claims; occupied slots drain before reuse."""
    return flows.save_capacity(data, key)


@router.get("/projects/{project_id}/workflows")
def workflow_page(project_id: UUID, request: Request, service: Service, flows: Flows):
    return render(
        request,
        "workflows.html",
        runs=flows.runs(project_id),
        capacity=flows.capacity(),
        **project_context(service, project_id),
    )


@router.get("/projects/{project_id}/workflows/new")
def new_run(project_id: UUID, request: Request, service: Service, flows: Flows):
    return render(
        request,
        "run_form.html",
        values=c.RunInput().model_dump(),
        capacity=flows.capacity(),
        **project_context(service, project_id),
    )


@router.post("/projects/{project_id}/workflows/new")
def start_run(project_id: UUID, request: Request, form: Submission, service: Service, flows: Flows):
    form["stop_on_failure"] = form.get("stop_on_failure") == "on"
    return submit(
        request,
        form,
        c.RunInput,
        lambda data, key: flows.create(project_id, data, key),
        lambda run: f"/runs/{run.id}",
        "run_form.html",
        capacity=flows.capacity(),
        **project_context(service, project_id),
    )


@router.get("/runs/{run_id}")
def run_page(run_id: UUID, request: Request, service: Service, flows: Flows):
    snapshot = flows.snapshot(run_id)
    return render(
        request,
        "run.html",
        snapshot=snapshot,
        values={},
        **project_context(service, snapshot.run.project_id),
    )


@router.post("/runs/{run_id}/control")
def run_control(run_id: UUID, request: Request, form: Submission, service: Service, flows: Flows):
    snapshot = flows.snapshot(run_id)
    return submit(
        request,
        form,
        c.ControlInput,
        lambda data, key: flows.control(run_id, data, key),
        lambda run: f"/runs/{run.id}",
        "run.html",
        snapshot=snapshot,
        **project_context(service, snapshot.run.project_id),
    )


@router.get("/workflows/capacity")
def capacity_page(request: Request, flows: Flows, saved: bool = False):
    return render(
        request,
        "capacity.html",
        values=flows.capacity().model_dump(),
        section="settings",
        notice="Concurrency limit saved." if saved else "",
    )


@router.post("/workflows/capacity")
def capacity_form(request: Request, form: Submission, flows: Flows):
    return submit(
        request,
        form,
        c.CapacityInput,
        flows.save_capacity,
        lambda _: "/workflows/capacity?saved=true",
        "capacity.html",
        section="settings",
    )
