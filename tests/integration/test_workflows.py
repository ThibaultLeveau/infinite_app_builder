import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from source_fixture import seed
from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from devloop.execution.docker import DockerRunner
from devloop.settings import Settings
from devloop.storage.database import make_engine
from devloop.storage.models import LoopSettings
from devloop.storage.runs import TERMINAL, RunRepository, db_time
from devloop.storage.runs_models import Attempt, Capacity, Publication, Run
from devloop.storage.workspace import WorkspaceRepository
from devloop.web.app import create_app
from devloop.workflow.runs import Workflows, job_input, validated_result
from devloop.workflow.runs_contracts import ControlInput, RunInput

pytestmark = pytest.mark.integration


@pytest.fixture
def context(monkeypatch, tmp_path):
    url = os.environ.get("DEVLOOP_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Run make integration with disposable PostgreSQL")
    assert make_url(url).database == "devloop_test"
    monkeypatch.setenv("DEVLOOP_DATABASE_URL", url)
    command.upgrade(Config("alembic.ini"), "head")
    settings = Settings(
        _env_file=None,
        environment="test",
        database_url=url,
        docs_dir=tmp_path,
        public_base_url="http://testserver",
        operator_api_token="fixture-workflow-token-" + "x" * 32,
    )
    engine = make_engine(settings)
    repository = RunRepository(engine)
    workspace = WorkspaceRepository(engine)
    project = workspace.save_project(
        dict(name="Workflow fixture " + str(uuid4()), description="Synthetic", **seed(engine)),
        str(uuid4()),
    )
    flows = Workflows(repository)
    with Session(engine) as session, session.begin():
        session.get(Capacity, 1).maximum = 4
    yield settings, engine, repository, flows, project["id"]
    # Test records are retained for the disposable backup/restore check, but no claims leak.
    with Session(engine) as session:
        runs = list(session.scalars(select(Run).where(Run.state.not_in(TERMINAL))))
        ids = [r.id for r in runs]
    for identity in ids:
        snap = flows.snapshot(identity)
        if snap.run.state != "stopping":
            flows.control(
                identity, ControlInput(action="cancel", version=snap.run.version), uuid4()
            )
    for identity in repository.occupied_ids():
        repository.cleanup(identity, "Disposable test cleanup")
    engine.dispose()


def expire(engine, identity):
    with Session(engine) as session, session.begin():
        session.get(Attempt, identity).lease_until = db_time(session) - timedelta(seconds=1)


def test_competing_claims_respect_global_and_project_capacity(context):
    _, engine, repo, flows, project = context
    with Session(engine) as session, session.begin():
        session.get(Capacity, 1).maximum = 2
        session.add(LoopSettings(project_id=project, max_concurrency=1))
    for _ in range(4):
        flows.create(project, RunInput(), uuid4())
    with ThreadPoolExecutor(max_workers=8) as pool:
        claims = list(pool.map(lambda i: repo.claim(f"worker-{i}"), range(8)))
    assert sum(c is not None for c in claims) == 1
    assert repo.capacity()["occupied"] == 1
    with Session(engine) as session, session.begin():
        session.get(LoopSettings, project).max_concurrency = 4
    with ThreadPoolExecutor(max_workers=8) as pool:
        claims = list(pool.map(lambda i: repo.claim(f"second-{i}"), range(8)))
    assert sum(c is not None for c in claims) == 1
    assert repo.capacity()["occupied"] == 2


def test_expired_owner_is_fenced_and_capacity_waits_for_cleanup(context):
    _, engine, repo, flows, project = context
    with Session(engine) as session, session.begin():
        session.get(Capacity, 1).maximum = 1
    run = flows.create(project, RunInput(), uuid4())
    first = repo.claim("original")
    identity = first["attempt"]["id"]
    expire(engine, identity)
    assert not repo.renew(identity, "original")
    assert repo.claim("replacement") is None
    assert repo.reap_candidates()[0]["id"] == identity
    assert repo.capacity()["occupied"] == 1
    repo.cleanup(identity, "Old container confirmed stopped")
    second = repo.claim("replacement")
    assert second["attempt"]["generation"] == 2
    assert not repo.finish(identity, "original", {"ok": True}, {"action": "continue"})
    assert flows.snapshot(run.id).attempts[0].state == "lost"


def test_pause_priority_and_cancellation_are_durable(context):
    settings, engine, repo, flows, project = context
    low = flows.create(project, RunInput(priority=4), uuid4())
    active = repo.claim("worker")
    high = flows.create(project, RunInput(priority=1), uuid4())
    paused = flows.control(high.id, ControlInput(action="pause", version=high.version), uuid4())
    assert repo.claim("second") is None
    flows.control(high.id, ControlInput(action="resume", version=paused.version), uuid4())
    assert repo.claim("second")["run"]["id"] == str(high.id)
    snapshot = Workflows(RunRepository(make_engine(settings))).snapshot(low.id)
    assert snapshot.nodes[0].state == "running"
    flows.control(low.id, ControlInput(action="cancel", version=snapshot.run.version), uuid4())
    assert not repo.renew(active["attempt"]["id"], "worker")
    assert flows.snapshot(low.id).run.state == "stopping"
    repo.cleanup(active["attempt"]["id"], "Cancelled container stopped")
    assert flows.snapshot(low.id).run.state == "cancelled"


@pytest.mark.parametrize("limit", ["deadline", "invocations"])
def test_budgets_stop_new_claims(context, limit):
    _, engine, repo, flows, project = context
    run = flows.create(project, RunInput(max_invocations=1), uuid4())
    if limit == "deadline":
        with Session(engine) as session, session.begin():
            session.get(Run, str(run.id)).deadline = db_time(session) - timedelta(seconds=1)
    else:
        claim = repo.claim("first")
        repo.cleanup(claim["attempt"]["id"], "Synthetic interrupted attempt")
    repo.tick()
    assert repo.claim("after-budget") is None
    assert flows.snapshot(run.id).run.state == "exhausted"


def test_workflow_http_idempotency_security_and_events(context):
    settings, _, _, _, project = context
    key = str(uuid4())
    headers = {
        "X-DevLoop-Api-Key": settings.operator_api_token.get_secret_value(),
        "Idempotency-Key": key,
    }
    with TestClient(create_app(settings)) as client:
        url = f"/api/v1/projects/{project}/runs"
        assert client.post(url, json={}).status_code == 403
        response = client.post(url, json={}, headers=headers)
        assert response.status_code == 201, response.text
        run = response.json()
        assert client.post(url, json={}, headers=headers).json() == run
        assert client.post(url, json={"scenario": "failure"}, headers=headers).status_code == 409
        assert (
            client.post(
                url, json={"scenario": "live"}, headers={**headers, "Idempotency-Key": str(uuid4())}
            ).status_code
            == 422
        )
        snapshot = client.get(f"/api/v1/runs/{run['id']}").json()
        assert snapshot["cursor"] == snapshot["run"]["sequence"] == 1
        assert client.get(f"/api/v1/runs/{run['id']}?after=1").json()["events"] == []
        assert client.get(f"/api/v1/runs/{run['id']}?after=-1").status_code == 422


@pytest.mark.parametrize(
    "scenario,stop_on_failure,expected",
    [
        ("revision", False, "succeeded"),
        ("failure", False, "exhausted"),
        ("failure", True, "failed"),
    ],
)
def test_isolated_parallel_fixture_iterations_and_publication_recovery(
    context, scenario, stop_on_failure, expected, monkeypatch
):
    settings, engine, repo, flows, project = context
    runner = DockerRunner(
        os.environ.get("DEVLOOP_RUNNER_IMAGE", "local/devloop-runner:development"),
        "integration-" + str(uuid4()),
        timeout=30,
    )
    stop = Event()
    runner.verify_isolation(stop)
    run = flows.create(
        project,
        RunInput(scenario=scenario, max_iterations=2, stop_on_failure=stop_on_failure),
        uuid4(),
    )
    observed_parallel = False
    deadline = time.monotonic() + 120

    def execute(claim):
        identity = claim["attempt"]["id"]
        try:
            raw = runner.execute(
                identity, job_input(claim), lambda: repo.renew(identity, "test-runner"), stop
            )
            result = validated_result(claim["node"]["role"], raw)
        finally:
            runner.remove(identity)
        if not flows.finish(claim, result):
            # A parallel failure can stop the run while this already-started job finishes.
            assert flows.snapshot(run.id).run.state in TERMINAL | {"stopping"}
            repo.cleanup(identity, "Parallel job stopped after workflow failure")

    try:
        while time.monotonic() < deadline:
            repo.tick()
            if flows.snapshot(run.id).run.state in TERMINAL:
                break
            claims = [claim for _ in range(2) if (claim := repo.claim("test-runner"))]
            observed_parallel |= len(claims) == 2
            with ThreadPoolExecutor(max_workers=2) as pool:
                list(pool.map(execute, claims))
            publish = repo.claim("test-publisher", publisher=True)
            if publish:
                original_finish = repo.finish

                def crash(*args, **kwargs):
                    raise RuntimeError("crash after simulated remote publication")

                monkeypatch.setattr(repo, "finish", crash)
                with pytest.raises(RuntimeError, match="crash"):
                    flows.publish(publish)
                monkeypatch.setattr(repo, "finish", original_finish)
                expire(engine, publish["attempt"]["id"])
                repo.tick()
                retry = repo.claim("restarted-publisher", publisher=True)
                assert retry
                assert flows.publish(retry)
            if not claims and not publish:
                time.sleep(0.1)
        snapshot = flows.snapshot(run.id)
        assert snapshot.run.state == expected, snapshot.model_dump()
        assert observed_parallel
        assert any(n.state == "failed" and n.role == "verify" for n in snapshot.nodes)
        assert any(n.iteration == 2 for n in snapshot.nodes) != stop_on_failure
        assert [e.sequence for e in snapshot.events] == list(range(1, snapshot.cursor + 1))
        assert repo.capacity()["occupied"] == 0
        with Session(engine) as session:
            publications = list(
                session.scalars(select(Publication).where(Publication.run_id == str(run.id)))
            )
        assert len(publications) == (1 if expected == "succeeded" else 0)
        if expected == "succeeded":
            final = next(n for n in snapshot.nodes if n.key == "publish").output
            assert "write_text" in final["diff"]
            assert len(final["commit_sha"]) == 40
            assert all(c["exit_code"] == 0 for c in final["checks"])
            assert any(c["exit_code"] != 0 for c in final["baseline_checks"])
    finally:
        for identity in runner.containers():
            runner.remove(identity)


@pytest.mark.parametrize("reason", ["expired", "cancelled"])
def test_reconciliation_stops_actual_container_before_slot_reuse(context, reason):
    _, engine, repo, flows, project = context
    with Session(engine) as session, session.begin():
        session.get(Capacity, 1).maximum = 1
    runner = DockerRunner(os.environ["DEVLOOP_RUNNER_IMAGE"], "crash-" + str(uuid4()))
    run = flows.create(project, RunInput(), uuid4())
    claim = repo.claim("interrupted-broker")
    identity = claim["attempt"]["id"]
    name = runner.create(identity)
    # Default fixture entrypoint waits for a complete stdin job: real running container,
    # no host execution or arbitrary target command introduced by the test.
    process = subprocess.Popen(
        ["docker", "start", "-ai", name],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if (
                runner.command("inspect", "--format", "{{.State.Running}}", name).stdout.strip()
                == "true"
            ):
                break
            time.sleep(0.1)
        else:
            pytest.fail("Fixture container did not start")
        if reason == "expired":
            expire(engine, identity)
        else:
            snap = flows.snapshot(run.id)
            flows.control(run.id, ControlInput(action="cancel", version=snap.run.version), uuid4())
        restarted = RunRepository(engine)
        assert restarted.claim("new-broker") is None
        assert restarted.reap_candidates()[0]["id"] == identity
        assert restarted.capacity()["occupied"] == 1
        runner.remove(identity)
        process.wait(timeout=10)
        assert runner.command("inspect", name).returncode != 0
        restarted.cleanup(identity, "Container termination confirmed after broker restart")
        assert restarted.capacity()["occupied"] == 0
        assert not repo.finish(identity, "interrupted-broker", {"ok": True}, {"action": "continue"})
        if reason == "expired":
            assert restarted.claim("new-broker")["attempt"]["generation"] == 2
        else:
            assert flows.snapshot(run.id).run.state == "cancelled"
    finally:
        runner.remove(identity)
        process.stdin.close()
        if process.poll() is None:
            process.kill()
        process.wait(timeout=10)
