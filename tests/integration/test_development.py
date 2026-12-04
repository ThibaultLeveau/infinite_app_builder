import os
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from source_fixture import seed
from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from devloop.settings import Settings
from devloop.storage.connections_models import Connection
from devloop.storage.database import make_engine
from devloop.storage.development import DevelopmentRepository
from devloop.storage.development_models import DevelopmentCycle as Cycle
from devloop.storage.development_models import DevelopmentJob as Job
from devloop.storage.runs import RunRepository, db_time
from devloop.storage.runs_models import Capacity
from devloop.storage.workspace import WorkspaceError, WorkspaceRepository
from devloop.web.app import create_app
from devloop.workflow.contracts import LoopInput
from devloop.workflow.development import digest
from devloop.workflow.development_contracts import DevelopmentConfig
from devloop.workflow.runs import Workflows
from devloop.workflow.runs_contracts import ControlInput, RunInput

pytestmark = pytest.mark.integration
BASE, HEAD, MERGED = "a" * 40, "b" * 40, "c" * 40
FILES = {
    "AGENTS.md": "Follow docs/architecture.md. Run node --test *.test.mjs.",
    "docs/architecture.md": (
        "## Technologies\nStatic HTML and JS.\n## File structure\nindex.html and game.test.mjs."
    ),
    "index.html": "<main><button>Play</button></main>",
    "game.test.mjs": "import test from 'node:test';test('synthetic',()=>{});",
}


@pytest.fixture
def context(monkeypatch):
    url = os.environ.get("DEVLOOP_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Run make integration with disposable PostgreSQL")
    assert make_url(url).database == "devloop_test"
    monkeypatch.setenv("DEVLOOP_DATABASE_URL", url)
    command.upgrade(Config("alembic.ini"), "head")
    engine = make_engine(Settings(_env_file=None, database_url=url))
    workspace = WorkspaceRepository(engine)
    project = workspace.save_project(
        {"name": "Live synthetic " + str(uuid4()), "description": "", **seed(engine)}, str(uuid4())
    )["id"]
    with Session(engine) as session, session.begin():
        session.get(Capacity, 1).maximum = 1
        codex = session.get(Connection, "codex")
        if not codex:
            codex = Connection(kind="codex", version=1)
            session.add(codex)
        codex.status, codex.config = "connected", {"model": "synthetic-model"}
        codex.details = {"response_verified": True}
    workspace.save_loop(
        project,
        LoopInput(
            template_id="continuous_improvement",
            objective="Improve a synthetic mowing game",
            max_iterations=2,
            max_runtime_minutes=30,
            max_concurrency=1,
        ).model_dump(),
        str(uuid4()),
    )
    repo = DevelopmentRepository(engine)
    repo.save_config(
        project,
        DevelopmentConfig(
            directory="/srv/synthetic/game",
            port=18999,
            max_tokens=200000,
        ).model_dump(),
        str(uuid4()),
    )
    yield engine, repo, project
    current = repo.snapshot(project)["loop"]
    repo.action(project, {"version": current["version"], "action": "stop"}, str(uuid4()))
    for identity in repo.runner_ids(reaping=True):
        repo.cleaned(identity)
    with Session(engine) as session:
        codex = list(
            session.scalars(
                select(Job)
                .join(Cycle)
                .where(Cycle.project_id == project, Job.consumer == "codex", Job.state == "reaping")
            )
        )
        for job in codex:
            repo.codex_cleaned(job.id, job.owner, job.generation)
    engine.dispose()


def action(repo, project, name):
    return repo.action(
        project,
        {"version": repo.snapshot(project)["loop"]["version"], "action": name},
        str(uuid4()),
    )


def test_unlimited_usage_keeps_pinned_reasoning_and_timeout(context):
    from threading import Event
    from types import SimpleNamespace

    from devloop.integrations.development_jobs import perform

    engine, repo, project = context
    with TestClient(
        create_app(
            Settings(
                _env_file=None,
                database_url=engine.url.render_as_string(hide_password=False),
                operator_api_token="synthetic-test-api-" + "x" * 32,
            )
        )
    ) as client:
        payload = DevelopmentConfig(
            version=repo.snapshot(project)["loop"]["version"],
            directory="/srv/synthetic/game",
            port=18999,
            reasoning_effort="high",
            codex_timeout_minutes=45,
        ).model_dump()
        saved = client.put(
            f"/api/v1/projects/{project}/development",
            json=payload,
            headers={
                "Idempotency-Key": str(uuid4()),
                "X-DevLoop-Api-Key": "synthetic-test-api-" + "x" * 32,
            },
        )
        assert saved.status_code == 200, saved.text
        assert saved.json()["config"]["max_tokens"] is None
    action(repo, project, "start")
    repo.tick()
    claim = to_stage(repo, "plan")
    assert claim["job"]["token_limit"] == 0

    def generate(
        role, instructions, context, model, budget, progress, reasoning_effort, timeout_seconds
    ):
        assert model == "synthetic-model" and reasoning_effort == "high"
        assert timeout_seconds == 2700
        assert budget is None
        progress.model_usage(10_000_001)
        return output(claim)

    perform(SimpleNamespace(generate=generate), repo, claim, claim["job"]["owner"], Event())
    next_call = to_stage(repo, "analyse")
    assert next_call["job"]["token_limit"] == 0
    assert finish(repo, next_call, output(next_call))
    action(repo, project, "stop")
    payload.update(
        version=repo.snapshot(project)["loop"]["version"],
        max_tokens=10_000_000,
        reasoning_effort="xhigh",
        codex_timeout_minutes=None,
    )
    repo.save_config(project, payload, str(uuid4()))
    snapshot = repo.snapshot(project)
    cycle = snapshot["cycles"][0]
    assert cycle["codex_timeout_minutes"] == 45
    assert snapshot["loop"]["config"]["codex_timeout_minutes"] is None
    assert cycle["model"] == "synthetic-model" and cycle["reasoning_effort"] == "high"
    assert cycle["token_limit"] == 0 and cycle["tokens"] == 10_000_001
    assert snapshot["loop"]["config"]["reasoning_effort"] == "xhigh"
    assert snapshot["loop"]["config"]["max_tokens"] is None


def finish(repo, claim, result, **kwargs):
    job = claim["job"]
    return repo.finish(job["id"], job["owner"], job["generation"], result, **kwargs)


def output(claim):
    stage, ctx = claim["job"]["stage"], claim["cycle"]["context"]
    return {
        "snapshot": {
            "repository_id": 321,
            "installation_id": 789,
            "base_sha": BASE,
            "source": {p: v for p, v in FILES.items() if p.endswith(".md")},
            "base_branch": "main",
        },
        "plan": {
            "result": {"summary": "Synthetic plan", "success_criteria": ["Play"], "constraints": []}
        },
        "analyse": {
            "result": {
                "needs_change": True,
                "title": "Add mowing",
                "delivery": {
                    "kind": "feature",
                    "user_capability": "Mow a garden",
                    "discoverable_entry_point": "Play button",
                    "priority_evidence": "",
                },
                "evidence": "No game yet",
                "objective_progress": "Playable game",
                "acceptance_criteria": ["Player can mow"],
            }
        },
        "issue": {"number": 1},
        "branch": {"branch": "devloop/synthetic", "base_sha": BASE},
        "develop": {
            "result": {
                "summary": "Synthetic fixture",
                "files": [{"path": p, "content": v} for p, v in FILES.items()],
            }
        },
        "verify": {
            "source_digest": digest(FILES),
            "passed": True,
            "tests_passed": 1,
            "browser_passed": True,
            "checks": [{"exit_code": 0}],
        },
        "review": {
            "result": {
                "passed": True,
                "summary": "Reviewed fixture",
                "findings": [],
                "release_note": {
                    "category": "feature",
                    "title": "Mow your first garden",
                    "summary": "A playable garden to explore and mow.",
                    "how_to_try": "Choose Play, then use the arrow keys to mow.",
                },
            }
        },
        "publish": {"head_sha": HEAD, "number": 2, "source_digest": digest(FILES)},
        "merge": {"head_sha": HEAD, "merge_sha": MERGED, "checks_passed": True, "merged": True},
        "deploy": {"revision": MERGED, "source_digest": ctx.get("candidate_digest"), "ready": True},
    }[stage]


def to_stage(repo, stage):
    for _ in range(20):
        for consumer in ("github", "codex", "runner", "ssh"):
            claim = repo.claim(consumer, "synthetic-owner")
            if claim:
                if claim["job"]["stage"] == stage:
                    return claim
                assert finish(repo, claim, output(claim), cleaned=consumer == "runner")
    raise AssertionError("Requested stage never became available")


def test_changelog_waits_for_verified_deployment_and_survives_restart(context):
    engine, repo, project = context
    assert repo.changelog(project) == {"entries": [], "next_before": None}
    action(repo, project, "start")
    repo.tick()
    for stage in ("review", "publish", "merge", "deploy"):
        claim = to_stage(repo, stage)
        assert repo.changelog(project)["entries"] == []
        assert repo.snapshot(project)["latest_release"] is None
        result = output(claim)
        if stage == "review":
            result["result"]["follow_ups"] = ["Offer a second garden later"]
        assert finish(repo, claim, result)
        repo.tick()
        assert repo.snapshot(project)["loop"]["cycle_count"] == (2 if stage == "deploy" else 1)
    entries = DevelopmentRepository(engine).changelog(project)["entries"]
    assert len(entries) == 1
    assert repo.snapshot(project)["latest_release"] == entries[0]
    entry = entries[0]
    assert entry["title"] == "Mow your first garden"
    assert entry["notes_source"] == "reviewed"
    assert entry["revision"] == MERGED and entry["released_at"]
    assert entry["how_to_try"] == "Choose Play, then use the arrow keys to mow."
    assert entry["pull_request_url"].endswith("/pull/2")
    assert not {"source", "candidate", "config", "verify"} & entry.keys()
    repo.tick()
    next_cycle = to_stage(repo, "plan")["cycle"]
    assert next_cycle["context"]["recent_releases"] == entries
    assert next_cycle["context"]["deferred_improvements"] == ["Offer a second garden later"]


def test_changelog_filters_history_paginates_and_escapes_notes(context):
    import copy

    from devloop.storage.development_models import DevelopmentLoop as Loop
    from devloop.storage.models import Project

    engine, repo, project = context
    action(repo, project, "start")
    repo.tick()
    claim = to_stage(repo, "deploy")
    assert finish(repo, claim, output(claim))
    with Session(engine) as session, session.begin():
        original = session.get(Cycle, claim["cycle"]["id"])
        evidence = copy.deepcopy(original.context)
        config = {**original.config, "public_url": "https://synthetic.example.invalid"}
        other = Project(
            name="Other " + str(uuid4()), name_key=str(uuid4()), repository="synthetic/other"
        )
        session.add(other)
        session.flush()
        other_id = other.id
        session.add(Loop(project_id=other.id, repository_key="synthetic/other", config=config))
        session.flush()

        def historical(number, *, state="succeeded", ctx=None, project_id=project, cfg=None):
            session.add(
                Cycle(
                    project_id=project_id,
                    number=number,
                    state=state,
                    stage="deploy",
                    objective="Synthetic history",
                    instruction="",
                    template_id="continuous_improvement",
                    config=cfg or config,
                    context=ctx if ctx is not None else copy.deepcopy(evidence),
                    deadline=original.deadline,
                    finished_at=original.finished_at,
                )
            )

        # Older deliveries must remain visible beyond the 30-cycle development snapshot.
        for number in range(2, 36):
            historical(number)
        historical(99, project_id=other_id)
        for number, state in enumerate(("idle", "attention", "cancelled", "running"), 36):
            historical(number, state=state)
        for number, (stage, key, bad) in enumerate(
            (
                ("deploy", "ready", False),
                ("deploy", "revision", "d" * 40),
                ("deploy", "source_digest", "0" * 64),
                ("merge", "merged", False),
                ("merge", "checks_passed", False),
                ("review", "passed", False),
                ("verify", "source_digest", "0" * 64),
            ),
            40,
        ):
            invalid = copy.deepcopy(evidence)
            invalid[stage][key] = bad
            historical(number, ctx=invalid)
        legacy = copy.deepcopy(evidence)
        legacy["review"].pop("release_note")
        legacy["analyse"]["title"] = "Earlier verified update"
        historical(47, ctx=legacy)
        malicious = copy.deepcopy(evidence)
        malicious["review"]["release_note"]["title"] = '<script>alert("synthetic")</script>'
        historical(
            48,
            ctx=malicious,
            cfg={**config, "public_url": "javascript:alert(1)", "repository": "//evil.invalid"},
        )

    first = repo.changelog(project)
    assert [entry["number"] for entry in first["entries"]] == [48, 47, *range(35, 17, -1)]
    assert first["next_before"] == 18
    assert first["entries"][0]["application_url"] is None
    assert first["entries"][0]["pull_request_url"] is None
    assert first["entries"][1]["notes_source"] == "legacy"
    assert "before detailed release notes" in first["entries"][1]["summary"]
    second = repo.changelog(project, before=first["next_before"])
    assert [entry["number"] for entry in second["entries"]] == list(range(17, 0, -1))
    assert second["next_before"] is None
    assert repo.changelog(other_id)["entries"][0]["number"] == 99
    assert repo.changelog(project, before=1)["entries"] == []
    with pytest.raises(WorkspaceError):
        repo.changelog(str(uuid4()))
    with TestClient(
        create_app(
            Settings(_env_file=None, database_url=engine.url.render_as_string(hide_password=False))
        )
    ) as client:
        url = f"/api/v1/projects/{project}/changelog"
        assert client.get(url).json() == first
        assert client.get(url + "?limit=1").json()["next_before"] == 48
        for query in ("limit=0", "limit=51", "before=0", "before=bad"):
            assert client.get(url + "?" + query).status_code == 422
        assert client.get(f"/api/v1/projects/{uuid4()}/changelog").status_code == 404
        html = client.get(f"/projects/{project}/changelog").text
        assert "&lt;script&gt;" in html and "<script>alert(" not in html
        assert "javascript:" not in html and "Older updates" in html
        assert "Earlier verified update" in client.get(f"/projects/{project}").text
        assert "No older updates" in client.get(f"/projects/{project}/changelog?before=1").text

    # Pin shipped history independently of failed/idle cycles and without provider I/O.
    with Session(engine) as session, session.begin():
        for cycle in session.scalars(
            select(Cycle).where(Cycle.project_id == project, Cycle.state == "running")
        ):
            cycle.state = "cancelled"
        session.get(Loop, project).cycle_count = 48
    repo.tick()
    with Session(engine) as session:
        latest = session.scalar(
            select(Cycle).where(Cycle.project_id == project, Cycle.number == 49)
        )
        assert [r["number"] for r in latest.context["recent_releases"]] == [
            48,
            47,
            *range(35, 27, -1),
        ]


def test_two_cycles_restart_pause_and_idempotent_start(context):
    engine, repo, project = context
    assert repo.snapshot(project)["cycles"] == []
    key, payload = str(uuid4()), {"version": 1, "action": "start"}
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: repo.action(project, payload, key), range(4)))
    assert all(r == results[0] for r in results)
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda _: repo.tick(), range(4)))
    assert len(repo.snapshot(project)["cycles"]) == 1
    claim = to_stage(repo, "plan")
    action(repo, project, "pause")
    assert finish(repo, claim, output(claim))
    assert repo.claim("codex", "paused") is None
    repo = DevelopmentRepository(engine)
    action(repo, project, "resume")
    deploy = to_stage(repo, "deploy")
    assert finish(repo, deploy, output(deploy))
    repo.tick()
    assert len(repo.snapshot(project)["cycles"]) == 2  # no artificial success delay
    second = to_stage(repo, "analyse")
    assert second["cycle"]["number"] == 2
    assert second["cycle"]["context"]["previous_cycles"][0]["state"] == "succeeded"
    no_change = {
        "result": {
            "needs_change": False,
            "title": "Nothing pending",
            "evidence": "Synthetic idle",
            "objective_progress": "Complete",
            "acceptance_criteria": [],
        }
    }
    assert finish(repo, second, no_change)
    snap = repo.snapshot(project)
    assert snap["cycles"][0]["state"] == "idle"
    assert snap["loop"]["state"] == "running"
    assert snap["loop"]["next_cycle_at"] > snap["cycles"][0]["finished_at"]


def test_runner_expiry_retains_shared_capacity_and_fences_old_owner(context):
    engine, repo, project = context
    action(repo, project, "start")
    repo.tick()
    claim = to_stage(repo, "verify")
    job = claim["job"]
    fixtures = RunRepository(engine)
    flows = Workflows(fixtures)
    run = flows.create(project, RunInput(), uuid4())
    assert fixtures.capacity()["occupied"] == 1
    assert fixtures.claim("fixture-owner") is None
    with Session(engine) as session, session.begin():
        session.get(Job, job["id"]).lease_until = db_time(session) - timedelta(seconds=1)
    repo.tick()
    assert repo.runner_ids(reaping=True) == {job["id"]}
    assert fixtures.claim("fixture-owner") is None
    assert not repo.progress(job["id"], job["owner"], job["generation"])
    with pytest.raises(WorkspaceError):
        action(repo, project, "reconcile")
    repo.cleaned(job["id"])
    action(repo, project, "reconcile")
    fixture = fixtures.claim("fixture-owner")
    assert fixture
    assert repo.claim("runner", "replacement") is None
    flows.control(
        run.id, ControlInput(action="cancel", version=flows.snapshot(run.id).run.version), uuid4()
    )
    fixtures.cleanup(fixture["attempt"]["id"], "Synthetic cleanup")
    replacement = repo.claim("runner", "replacement")
    assert replacement["job"]["generation"] == 2
    assert not finish(repo, claim, output(claim), cleaned=True)
    assert finish(repo, replacement, output(replacement), cleaned=True)


def test_model_usage_checkpoint_reconciliation_and_budget(context):
    engine, repo, project = context
    action(repo, project, "start")
    repo.tick()
    claim = to_stage(repo, "plan")
    job = claim["job"]
    assert repo.progress(
        job["id"], job["owner"], job["generation"], tokens=100, checkpoint={"safe": 1}
    )
    assert not finish(repo, claim, None, reason="Synthetic interruption")
    action(repo, project, "reconcile")
    retry = repo.claim("codex", "new-owner")
    assert retry["job"]["tokens"] == 0
    assert retry["job"]["checkpoint"] == {"safe": 1}
    job = retry["job"]
    assert repo.progress(job["id"], job["owner"], job["generation"], tokens=20)
    assert finish(repo, retry, output(retry))
    with Session(engine) as session, session.begin():
        cycle = session.get(Cycle, retry["cycle"]["id"])
        assert cycle.tokens == 120
        cycle.model_calls = cycle.config["max_model_calls"]
    assert repo.claim("codex", "exhausted") is None
    assert repo.snapshot(project)["loop"]["state"] == "attention"
    with pytest.raises(WorkspaceError):
        action(repo, project, "reconcile")


@pytest.mark.parametrize("candidate", [False, True])
def test_legacy_token_limits_do_not_cancel_provider_or_hide_usage(context, candidate):
    from threading import Event
    from types import SimpleNamespace

    from devloop.integrations.development_jobs import perform

    engine, repo, project = context
    action(repo, project, "start")
    repo.tick()
    claim = to_stage(repo, "review" if candidate else "plan")
    with Session(engine) as session, session.begin():
        cycle = session.get(Cycle, claim["cycle"]["id"])
        cycle.config = {**cycle.config, "max_tokens": 200000}
        cycle.tokens = 199995
        session.get(Job, claim["job"]["id"]).token_limit = 1000
    # Simulate an already-issued legacy claim reaching the new connector.
    claim["job"]["token_limit"] = 1000

    def generate(*args, reasoning_effort, timeout_seconds):
        assert args[-2] is None
        args[-1].model_usage(10_000_020)
        return output(claim)

    perform(SimpleNamespace(generate=generate), repo, claim, claim["job"]["owner"], Event())
    snapshot = repo.snapshot(project)
    current = snapshot["cycles"][0]
    job = next(j for j in current["jobs"] if j["id"] == claim["job"]["id"])
    assert current["tokens"] == 10_200_015
    assert job["tokens"] == 10_000_020 and job["state"] == "succeeded"
    assert snapshot["loop"]["state"] == "running"
    assert RunRepository(engine).capacity()["occupied"] == 0
    with TestClient(
        create_app(
            Settings(_env_file=None, database_url=engine.url.render_as_string(hide_password=False))
        )
    ) as client:
        response = client.get(f"/api/v1/projects/{project}/development").json()
        assert response["cycles"][0]["token_limit"] == 0
        assert all(j["token_limit"] == 0 for j in response["cycles"][0]["jobs"])
        html = client.get(f"/projects/{project}/development/progress").text
        assert "10,200,015 reported tokens (no limit)" in html


def test_parallel_usage_does_not_reserve_or_block_other_claims(context):
    engine, repo, project = context
    parallel_setup(engine, repo, project)
    first = repo.claim("codex", "owner")
    job = first["job"]
    assert repo.progress(job["id"], job["owner"], job["generation"], tokens=10_000_001)
    # Repeated cumulative notifications must not double charge.
    assert repo.progress(job["id"], job["owner"], job["generation"], tokens=10_000_001)
    second = repo.claim("codex", "peer")
    assert second and second["job"]["token_limit"] == 0
    peer = second["job"]
    assert repo.progress(peer["id"], peer["owner"], peer["generation"], tokens=10_000_002)
    assert repo.snapshot(project)["cycles"][0]["tokens"] == 20_000_003
    assert repo.snapshot(project)["loop"]["state"] == "running"


@pytest.mark.parametrize("cause", ["shutdown", "connection", "deadline"])
def test_provider_cancellation_keeps_specific_non_budget_cause(context, cause):
    from threading import Event
    from types import SimpleNamespace

    from devloop.integrations.development_jobs import perform

    engine, repo, project = context
    action(repo, project, "start")
    repo.tick()
    claim = to_stage(repo, "plan")
    stop = Event()

    def generate(*args, reasoning_effort, timeout_seconds):
        assert timeout_seconds is None
        assert reasoning_effort == "xhigh"
        if cause == "shutdown":
            stop.set()
        else:
            with Session(engine) as session, session.begin():
                if cause == "connection":
                    session.get(Connection, "codex").version += 1
                else:
                    session.get(Cycle, claim["cycle"]["id"]).deadline = db_time(
                        session
                    ) - timedelta(seconds=1)
        args[-1].renew()

    perform(SimpleNamespace(generate=generate), repo, claim, claim["job"]["owner"], stop)
    snapshot = repo.snapshot(project)
    expected = {
        "shutdown": "execution service stopped",
        "connection": "connection or project target changed",
        "deadline": "runtime budget",
    }
    assert expected[cause] in snapshot["loop"]["reason"]
    assert snapshot["reconcile_available"] is (cause == "shutdown")
    assert repo.claim("codex", "unexpected") is None


def test_high_usage_accepts_current_result_and_next_call(context):
    engine, repo, project = context
    action(repo, project, "start")
    repo.tick()
    claim = to_stage(repo, "plan")
    job = claim["job"]
    assert repo.progress(job["id"], job["owner"], job["generation"], tokens=10_000_001)
    assert finish(repo, claim, output(claim))
    assert repo.claim("codex", "next") is not None


def test_high_usage_does_not_bypass_lease_expiry_and_process_cleanup(context):
    engine, repo, project = context
    action(repo, project, "start")
    repo.tick()
    claim = to_stage(repo, "plan")
    job = claim["job"]
    assert repo.progress(job["id"], job["owner"], job["generation"], tokens=10_000_001)
    with Session(engine) as session, session.begin():
        session.get(Job, job["id"]).lease_until = db_time(session) - timedelta(seconds=1)
    repo.tick()
    assert RunRepository(engine).capacity()["occupied"] == 1
    assert not repo.snapshot(project)["reconcile_available"]
    repo.codex_cleaned(job["id"], job["owner"], job["generation"])
    snapshot = repo.snapshot(project)
    assert RunRepository(engine).capacity()["occupied"] == 0
    assert "lease expired" in snapshot["loop"]["reason"]
    assert snapshot["cycles"][0]["tokens"] == 10_000_001


def test_visual_evidence_persists_but_snapshot_does_not_repeat_binary_data(context):
    from test_visual_evidence import CAPTURE

    from devloop.execution.evidence import image_metadata, validate_images

    engine, repo, project = context
    action(repo, project, "start")
    repo.tick()
    claim = to_stage(repo, "verify")
    result = output(claim)
    result["images"] = validate_images([CAPTURE])
    result["screenshots"] = image_metadata(result["images"])
    assert finish(repo, claim, result, cleaned=True)
    with Session(engine) as session:
        saved = session.get(Cycle, claim["cycle"]["id"])
        assert saved.context["verify"]["images"] == result["images"]
    public = repo.snapshot(project)["cycles"][0]["context"]["verify"]
    assert "images" not in public and public["screenshots"] == result["screenshots"]
    review = repo.claim("codex", "visual-review")
    assert review["cycle"]["context"]["verify"]["images"] == result["images"]
    finish(repo, review, output(review))


def test_connection_change_fences_claim_and_stopping_removes_runner(context):
    engine, repo, project = context
    action(repo, project, "start")
    repo.tick()
    claim = to_stage(repo, "verify")
    action(repo, project, "stop")
    assert repo.runner_ids(reaping=True) == {claim["job"]["id"]}
    assert not finish(repo, claim, output(claim), cleaned=True)
    with pytest.raises(WorkspaceError):
        action(repo, project, "start")
    repo.cleaned(claim["job"]["id"])
    action(repo, project, "start")
    repo.tick()
    with Session(engine) as session, session.begin():
        session.get(Connection, "github").version += 1
    assert repo.claim("github", "stale") is None
    assert repo.snapshot(project)["loop"]["state"] == "attention"
    with Session(engine) as session:
        assert all(
            j.state != "running"
            for j in session.scalars(select(Job).join(Cycle).where(Cycle.project_id == project))
        )


def test_http_config_controls_and_html_share_persistence_and_csrf(context, tmp_path):
    engine, repo, project = context
    token = "synthetic-development-api-" + "x" * 32
    app = create_app(
        Settings(
            _env_file=None,
            environment="test",
            docs_dir=tmp_path,
            database_url=engine.url.render_as_string(hide_password=False),
            operator_api_token=token,
            public_base_url="http://testserver",
        )
    )
    path = f"/api/v1/projects/{project}/development"
    form_path = f"/projects/{project}/development"
    with TestClient(app) as client:
        assert client.get(path).json()["cycles"] == []
        page = client.get(form_path)
        assert page.status_code == 200 and "Start workflow" in page.text
        fields = {
            name: re.search(rf'name="{name}" value="([^"]+)"', page.text)[1]
            for name in ("_csrf", "_key")
        }
        assert (
            client.post(
                form_path + "/actions", data={**fields, "version": 1, "action": "start"}
            ).status_code
            == 403
        )
        started = client.post(
            form_path + "/actions",
            headers={"Origin": "http://testserver"},
            data={**fields, "version": 1, "action": "start"},
        )
        assert started.status_code == 200 and "Pause workflow" in started.text
        assert repo.snapshot(project)["loop"]["state"] == "running"
        assert repo.snapshot(project)["cycles"] == []  # HTTP never runs scheduling/providers
        headers = {"X-DevLoop-Api-Key": token, "Idempotency-Key": str(uuid4())}
        data = {"action": "pause", "version": 2}
        paused = client.post(path + "/actions", headers=headers, json=data)
        assert paused.status_code == 202, paused.text
        assert client.post(path + "/actions", headers=headers, json=data).json() == paused.json()
        assert "Resume workflow" in client.get(form_path + "/progress").text
        headers["Idempotency-Key"] = str(uuid4())
        assert client.post(path + "/actions", headers=headers, json=data).status_code == 409


def parallel_setup(engine, repo, project):
    from devloop.storage.models import LoopSettings

    with Session(engine) as session, session.begin():
        session.get(Capacity, 1).maximum = 5
        session.get(LoopSettings, project).max_concurrency = 5
    loop = repo.snapshot(project)["loop"]
    repo.save_config(
        project,
        DevelopmentConfig(
            version=loop["version"],
            directory="/srv/synthetic/game",
            port=18999,
            max_tokens=200000,
            parallel_developers=3,
        ).model_dump(),
        str(uuid4()),
    )
    action(repo, project, "start")
    repo.tick()
    snapshot = to_stage(repo, "snapshot")
    assert finish(repo, snapshot, {**output(snapshot), "source": {"index.html": "old page"}})
    partition = to_stage(repo, "partition")
    files = {
        **FILES,
        "scene.mjs": "export const scene = 1;",
        "style.css": "main {color:black}",
        "controls.mjs": "export const controls = [];",
    }
    tasks = [
        {"title": paths[0], "instruction": "Complete the assigned outcome", "paths": paths}
        for paths in (
            ["index.html", "AGENTS.md", "docs/architecture.md"],
            ["game.test.mjs", "controls.mjs"],
            ["scene.mjs", "style.css"],
        )
    ]
    assert finish(
        repo, partition, {"result": {"interfaces": "Independent fixture files", "tasks": tasks}}
    )
    return files


def test_three_real_connector_tasks_overlap_and_aggregate_once(context):
    from threading import Event
    from types import SimpleNamespace

    from devloop.connector import submit_work

    engine, repo, project = context
    files = parallel_setup(engine, repo, project)
    ready, release = Event(), Event()
    started = []

    def generate(
        role, instructions, context, model, budget, progress, reasoning_effort, timeout_seconds
    ):
        assert timeout_seconds is None
        assert reasoning_effort == "xhigh"
        started.append(context["developer_task"]["paths"][0])
        if len(started) == 3:
            ready.set()
        assert release.wait(10)
        progress.model_usage(20)
        path = context["developer_task"]["paths"][0]
        change = {"path": path, "content": files[path]}
        if path == "index.html":
            change = {
                "path": path,
                "content": None,
                "edits": [{"before": "old page", "after": files[path]}],
            }
        return {
            "result": {
                "summary": path,
                "files": [
                    change,
                    *(
                        {"path": p, "content": files[p]}
                        for p in context["developer_task"]["paths"][1:]
                    ),
                ],
            }
        }

    providers = {"codex": SimpleNamespace(generate=generate)}
    futures = []
    try:
        with ThreadPoolExecutor(max_workers=6) as pool:
            submit_work(
                pool,
                futures,
                providers,
                providers,
                SimpleNamespace(claim=lambda *_: None),
                repo,
                "parallel-connector",
                Event(),
            )
            try:
                assert ready.wait(10), started
                assert len(futures) == 3
                snap = repo.snapshot(project)
                active = [j for j in snap["cycles"][0]["jobs"] if j["state"] == "running"]
                assert len(active) == 3
                assert len({j["task"]["title"] for j in active}) == 3
                assert RunRepository(engine).capacity()["occupied"] == 3
                assert repo.claim("codex", "fourth") is None
                assert all(j["token_limit"] == 0 for j in active)
            finally:
                release.set()
            for future, *_ in futures:
                future.result(timeout=10)
    finally:
        release.set()
    verification = repo.claim("runner", "verify-combined")
    assert verification and verification["cycle"]["context"]["candidate"] == files
    assert verification["cycle"]["tokens"] == 60
    assert (
        len([j for j in repo.snapshot(project)["cycles"][0]["jobs"] if j["stage"] == "verify"]) == 1
    )
    assert finish(
        repo,
        verification,
        {
            **output(verification),
            "source_digest": digest(files),
        },
        cleaned=True,
    )


def test_new_conversation_decision_fences_pending_publication_and_pins_next_cycle(context):
    engine, repo, project = context
    workspace = WorkspaceRepository(engine)
    action(repo, project, "start")
    repo.tick()
    review = to_stage(repo, "review")
    key = str(uuid4())
    payload = {"folder_id": None, "title": "3D direction", "message": "Third-person 3D garden"}
    chat = workspace.create_chat(project, payload, key)
    assert workspace.create_chat(project, payload, key) == chat
    assert workspace.decisions(project)["version"] == 1
    assert not repo.progress(
        review["job"]["id"], review["job"]["owner"], review["job"]["generation"]
    )
    assert not finish(repo, review, output(review))
    assert repo.claim("github", "obsolete-publisher") is None
    repo.tick()
    snap = repo.snapshot(project)
    assert snap["cycles"][1]["state"] == "cancelled"
    assert snap["cycles"][0]["context"]["operator_decisions"]["version"] == 1
    assert "Third-person 3D" in snap["cycles"][0]["context"]["operator_decisions"]["markdown"]
    workspace.create_message(
        chat["id"], {"body": "This is only a note", "is_decision": False}, str(uuid4())
    )
    assert workspace.decisions(project)["version"] == 1
    workspace.create_message(chat["id"], {"body": "Prefer a warm evening light"}, str(uuid4()))
    document = workspace.decisions(project)
    assert document["version"] == 2 and "Third-person 3D" in document["markdown"]
    with pytest.raises(WorkspaceError, match="changed"):
        workspace.save_decisions(project, {"version": 1, "document": "stale"}, str(uuid4()))
    workspace.save_decisions(
        project, {"version": 2, "document": "Consolidated 3D direction"}, str(uuid4())
    )
    from devloop.storage.models import ProjectDecision

    with Session(engine) as session:
        rows = list(
            session.scalars(select(ProjectDecision).where(ProjectDecision.project_id == project))
        )
        assert len(rows) == 3
        assert rows[0].document != "Consolidated 3D direction"


def test_new_decision_does_not_abandon_an_already_authorized_merge(context):
    engine, repo, project = context
    action(repo, project, "start")
    repo.tick()
    merge = to_stage(repo, "merge")
    job = merge["job"]
    assert repo.progress(
        job["id"], job["owner"], job["generation"], checkpoint={"merge_attempted": True}
    )
    WorkspaceRepository(engine).save_decisions(
        project, {"version": 0, "document": "New direction"}, str(uuid4())
    )
    assert finish(repo, merge, output(merge))
    deploy = repo.claim("ssh", "finish-release")
    assert deploy and finish(repo, deploy, output(deploy))
    repo.tick()
    assert repo.snapshot(project)["cycles"][0]["context"]["operator_decisions"]["version"] == 1


def test_parallel_capacity_and_stop_hold_slots_until_codex_cleanup(context):
    from devloop.storage.models import LoopSettings

    engine, repo, project = context
    parallel_setup(engine, repo, project)
    with Session(engine) as session, session.begin():
        session.get(LoopSettings, project).max_concurrency = 2
    first, second = repo.claim("codex", "owner"), repo.claim("codex", "owner")
    assert first and second
    assert repo.claim("codex", "third") is None  # One assignment remains queued.
    action(repo, project, "stop")
    assert RunRepository(engine).capacity()["occupied"] == 2
    for claim in (first, second):
        job = claim["job"]
        assert not repo.progress(job["id"], job["owner"], job["generation"])
        repo.codex_cleaned(job["id"], job["owner"], job["generation"])
    assert RunRepository(engine).capacity()["occupied"] == 0
    assert not finish(repo, first, {"result": {"summary": "Late result", "files": []}})


@pytest.mark.parametrize("edits", [False, True])
def test_parallel_out_of_scope_and_invalid_results_cannot_publish_after_high_usage(context, edits):
    engine, repo, project = context
    parallel_setup(engine, repo, project)
    claim = repo.claim("codex", "owner")
    bad = {
        "result": {
            "summary": "Outside assignment",
            "files": [
                {
                    "path": "unowned.mjs",
                    "content": None if edits else "",
                    "edits": [{"before": "old", "after": "new"}] if edits else [],
                }
            ],
        }
    }
    assert not finish(repo, claim, bad)
    assert repo.snapshot(project)["loop"]["state"] == "attention"
    action(repo, project, "reconcile")
    retry = repo.claim("codex", "replacement")
    job = retry["job"]
    assert repo.progress(job["id"], job["owner"], job["generation"], tokens=10_000_001)
    assert not finish(repo, retry, bad)
    assert repo.snapshot(project)["cycles"][0]["tokens"] == 10_000_001
    assert repo.claim("github", "publisher") is None


def exhausted_candidate(engine, repo, project):
    from devloop.storage.models import LoopSettings

    with Session(engine) as session, session.begin():
        session.get(LoopSettings, project).max_iterations = 1
    action(repo, project, "start")
    repo.tick()
    plan = to_stage(repo, "plan")
    job = plan["job"]
    assert repo.progress(job["id"], job["owner"], job["generation"], tokens=37)
    assert finish(repo, plan, output(plan))
    verification = to_stage(repo, "verify")
    assert finish(
        repo,
        verification,
        {
            **output(verification),
            "passed": False,
            "checks": [
                {
                    "name": "Synthetic failure",
                    "exit_code": 1,
                    "output": "Repair the synthetic control.",
                }
            ],
        },
        cleaned=True,
    )
    assert repo.snapshot(project)["retry_candidate_available"]
    return verification["cycle"]["id"]


@pytest.mark.parametrize("terminal", [False, True])
def test_legacy_token_stop_is_preserved_and_can_be_explicitly_reconciled(context, terminal):
    from devloop.storage.development_models import DevelopmentLoop as Loop

    engine, repo, project = context
    action(repo, project, "start")
    repo.tick()
    claim = to_stage(repo, "plan")
    reason = "The cycle token budget is exhausted (200,100 / 200,000 reported tokens)."
    with Session(engine) as session, session.begin():
        cycle, loop = session.get(Cycle, claim["cycle"]["id"]), session.get(Loop, project)
        cycle.config = {**cycle.config, "max_tokens": 200000}
        cycle.tokens = 200100
        cycle.reason = loop.reason = reason
        cycle.state, loop.state = (
            ("cancelled", "stopped") if terminal else ("attention", "attention")
        )
        job = session.get(Job, claim["job"]["id"])
        job.state, job.reason = "attention", reason
    repo.tick()
    snapshot = repo.snapshot(project)
    assert snapshot["cycles"][0]["reason"] == reason
    assert snapshot["reconcile_available"] is (not terminal)
    repo.tick()
    assert repo.snapshot(project) == snapshot
    if not terminal:
        action(repo, project, "reconcile")
        retry = repo.claim("codex", "replacement")
        assert retry and retry["cycle"]["tokens"] == 200100


def test_high_usage_still_allows_transient_retry(context):
    engine, repo, project = context
    action(repo, project, "start")
    repo.tick()
    claim = to_stage(repo, "plan")
    job = claim["job"]
    assert repo.progress(job["id"], job["owner"], job["generation"], tokens=10_000_001)
    assert not repo.finish(
        job["id"],
        job["owner"],
        job["generation"],
        reason="Codex timed out.",
        cleaned=True,
        retryable=True,
    )
    with Session(engine) as session, session.begin():
        saved = session.get(Job, job["id"])
        assert saved.state == "queued"
        assert saved.checkpoint["codex_retry_history"][0]["tokens"] == 10_000_001
        saved.ready_at = db_time(session)
    retry = repo.claim("codex", "replacement")
    assert retry["job"]["tokens"] == 0
    assert retry["cycle"]["tokens"] == 10_000_001


def test_candidate_continuation_is_explicit_durable_idempotent_and_rechecks_full_source(
    context, tmp_path
):
    engine, repo, project = context
    identity = exhausted_candidate(engine, repo, project)
    original = repo.snapshot(project)["cycles"][0]
    token = "synthetic-continuation-" + "x" * 32
    app = create_app(
        Settings(
            _env_file=None,
            environment="test",
            docs_dir=tmp_path,
            database_url=engine.url.render_as_string(hide_password=False),
            operator_api_token=token,
            public_base_url="http://testserver",
        )
    )
    path = f"/api/v1/projects/{project}/development"
    with TestClient(app) as client:
        assert "Continue saved candidate" in client.get(f"/projects/{project}/development").text
        data = {"action": "retry_candidate", "version": repo.snapshot(project)["loop"]["version"]}
        headers = {"X-DevLoop-Api-Key": token, "Idempotency-Key": str(uuid4())}
        response = client.post(path + "/actions", json=data, headers=headers)
        assert response.status_code == 202, response.text
        assert client.post(path + "/actions", json=data, headers=headers).json() == response.json()
        headers["Idempotency-Key"] = str(uuid4())
        assert client.post(path + "/actions", json=data, headers=headers).status_code == 409
        assert len(client.get(path).json()["cycles"]) == 1  # HTTP records intent only.
    repo = DevelopmentRepository(engine)
    action(repo, project, "pause")
    with Session(engine) as session, session.begin():
        session.get(Cycle, identity).deadline = db_time(session) - timedelta(seconds=1)
    repo.tick()
    assert len(repo.snapshot(project)["cycles"]) == 1
    action(repo, project, "resume")
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(lambda _: repo.tick(), range(3)))
    snapshot = repo.snapshot(project)
    current, previous = snapshot["cycles"]
    assert current["number"] == 2 and current["tokens"] == current["model_calls"] == 0
    assert previous["tokens"] == original["tokens"] == 37
    assert previous["model_calls"] == original["model_calls"]
    assert previous["state"] == "cancelled" and previous["context"]["continued_in_cycle"] == 2
    assert current["deadline"] > original["deadline"]
    assert current["context"]["continuation"]["cycle"] == 1
    assert "candidate" not in current["context"] and "verify" not in current["context"]
    claim = repo.claim("github", "fresh-base")
    assert claim["cycle"]["context"]["candidate"] == FILES
    assert finish(repo, claim, output(claim))
    develop = to_stage(repo, "develop")
    assert develop["cycle"]["context"]["candidate"] == FILES
    assert finish(
        repo,
        develop,
        {
            "result": {
                "summary": "Repair",
                "files": [
                    {
                        "path": "index.html",
                        "content": None,
                        "edits": [{"before": "Play", "after": "Play again"}],
                    }
                ],
            }
        },
    )
    verify = repo.claim("runner", "new-verification")
    assert "Play again" in verify["cycle"]["context"]["candidate"]["index.html"]
    assert "verify" not in verify["cycle"]["context"]
    assert repo.claim("github", "no-release-before-checks") is None
    with Session(engine) as session:
        assert session.get(Cycle, identity).context["candidate"] == FILES


@pytest.mark.parametrize(
    "blocker", ["decision", "digest", "base", "publication", "cleanup", "remaining"]
)
def test_candidate_continuation_fences_changed_or_unsafe_work(context, blocker):
    engine, repo, project = context
    identity = exhausted_candidate(engine, repo, project)
    if blocker == "decision":
        WorkspaceRepository(engine).create_chat(
            project,
            {"folder_id": None, "title": "New direction", "message": "Synthetic new priority"},
            str(uuid4()),
        )
    else:
        with Session(engine) as session, session.begin():
            cycle = session.get(Cycle, identity)
            if blocker == "digest":
                cycle.context = {**cycle.context, "candidate_digest": "wrong"}
            elif blocker == "base":
                cycle.context = {**cycle.context, "base_sha": "invalid"}
            elif blocker == "publication":
                session.add(
                    Job(
                        cycle_id=identity,
                        sequence=99,
                        stage="publish",
                        consumer="github",
                        state="attention",
                        checkpoint={"attempted": True},
                    )
                )
            elif blocker == "cleanup":
                session.scalar(
                    select(Job).where(Job.cycle_id == identity, Job.stage == "verify")
                ).state = "reaping"
            else:
                cycle.config = {**cycle.config, "max_iterations": 2}
    assert not repo.snapshot(project)["retry_candidate_available"]
    with pytest.raises(WorkspaceError):
        action(repo, project, "retry_candidate")
    assert len(repo.snapshot(project)["cycles"]) == 1


@pytest.mark.parametrize("limit", ["deadline", "model_calls"])
def test_candidate_continuation_uses_new_limits_without_rewriting_exhausted_usage(context, limit):
    engine, repo, project = context
    identity = exhausted_candidate(engine, repo, project)
    with Session(engine) as session, session.begin():
        cycle = session.get(Cycle, identity)
        cycle.config = {**cycle.config, "max_iterations": 2}
        exhausted = (
            db_time(session) - timedelta(seconds=1)
            if limit == "deadline"
            else cycle.config["max_" + limit]
        )
        setattr(cycle, limit, exhausted)
    assert repo.snapshot(project)["retry_candidate_available"]
    action(repo, project, "retry_candidate")
    repo.tick()
    with Session(engine) as session:
        assert getattr(session.get(Cycle, identity), limit) == exhausted
    current = repo.snapshot(project)["cycles"][0]
    assert current["tokens"] == current["model_calls"] == 0
    assert current["number"] == 2


def test_candidate_continuation_revalidates_direction_and_repository_base(context):
    engine, repo, project = context
    exhausted_candidate(engine, repo, project)
    action(repo, project, "retry_candidate")
    repo.tick()
    snapshot = repo.claim("github", "changed-base")
    assert finish(repo, snapshot, {**output(snapshot), "base_sha": "d" * 40})
    assert repo.snapshot(project)["loop"]["state"] == "attention"
    assert "base changed" in repo.snapshot(project)["cycles"][0]["reason"]
    assert repo.claim("codex", "no-stale-candidate") is None
    assert repo.claim("github", "no-publication") is None


@pytest.mark.parametrize("action_after_request", ["stop", "new_decision"])
def test_pending_candidate_continuation_can_be_cancelled_before_worker_creation(
    context, action_after_request
):
    engine, repo, project = context
    exhausted_candidate(engine, repo, project)
    action(repo, project, "retry_candidate")
    if action_after_request == "stop":
        action(repo, project, "stop")
        action(repo, project, "start")
    else:
        WorkspaceRepository(engine).create_chat(
            project,
            {"folder_id": None, "title": "Changed", "message": "Different synthetic direction"},
            str(uuid4()),
        )
    repo.tick()
    snapshot = repo.snapshot(project)
    if action_after_request == "stop":
        assert len(snapshot["cycles"]) == 2
        assert "continuation" not in snapshot["cycles"][0]["context"]
    else:
        assert len(snapshot["cycles"]) == 1 and snapshot["loop"]["state"] == "attention"


def make_retry_ready(engine, identity):
    with Session(engine) as session, session.begin():
        session.get(Job, identity).ready_at = db_time(session) - timedelta(seconds=1)


@pytest.mark.parametrize("failure", ["transport", "missing", "invalid", "conflicting"])
def test_codex_retry_is_durable_delayed_fenced_and_bounded(context, failure):
    from threading import Event
    from types import SimpleNamespace

    from devloop.agents.development import Plan
    from devloop.integrations.codex import CodexTransientFailure, structured_output
    from devloop.integrations.development_jobs import perform

    engine, repo, project = context
    action(repo, project, "start")
    repo.tick()
    claim = to_stage(repo, "plan")
    identity = claim["job"]["id"]

    def generate(*args, **kwargs):
        args[5].model_usage(17)
        if failure == "transport":
            raise CodexTransientFailure("Codex timed out while preparing its response.")
        texts = {
            "missing": [],
            "invalid": ["private invalid output"],
            "conflicting": [
                '{"summary":"First","success_criteria":["Play"],"constraints":[]}',
                '{"summary":"Second","success_criteria":["Play"],"constraints":[]}',
            ],
        }[failure]
        events = [
            {
                "method": "item/completed",
                "params": {
                    "threadId": "thread",
                    "turnId": "turn",
                    "item": {"type": "agentMessage", "phase": "final_answer", "text": text},
                },
            }
            for text in texts
        ]
        structured_output(events, Plan, "thread", "turn")

    for attempt, delay in enumerate((30, 120, None), 1):
        perform(SimpleNamespace(generate=generate), repo, claim, claim["job"]["owner"], Event())
        snap = repo.snapshot(project)
        cycle = snap["cycles"][0]
        job = next(j for j in cycle["jobs"] if str(j["id"]) == identity)
        assert cycle["tokens"] == attempt * 17
        assert cycle["model_calls"] == attempt
        assert RunRepository(engine).capacity()["occupied"] == 0
        assert not finish(repo, claim, output(claim))  # late result cannot advance or retry twice
        if delay is None:
            assert snap["loop"]["state"] == cycle["state"] == job["state"] == "attention"
            assert "Automatic retries exhausted (2/2)" in job["reason"]
            assert snap["reconcile_available"]
            break
        assert snap["loop"]["state"] == cycle["state"] == "running"
        assert job["state"] == "queued" and "no action is needed" in job["reason"]
        with Session(engine) as session:
            saved = session.get(Job, identity)
            history = saved.checkpoint["codex_retry_history"]
            assert len(history) == attempt and history[-1]["tokens"] == 17
            failed_at = datetime.fromisoformat(history[-1]["failed_at"])
            assert (saved.ready_at - failed_at).total_seconds() == delay
        repo = DevelopmentRepository(engine)
        repo.recover_codex("replacement")  # restarting a connector preserves scheduled retries
        repo.tick()
        assert repo.claim("codex", "replacement") is None
        make_retry_ready(engine, identity)
        claim = repo.claim("codex", "replacement")
        assert claim["job"]["id"] == identity and claim["job"]["generation"] == attempt + 1
        assert claim["job"]["tokens"] == 0


@pytest.mark.parametrize("control", ["pause", "stop", "connection", "decisions", "deadline"])
def test_codex_queued_retry_obeys_operator_and_lifecycle_fences(context, control):
    engine, repo, project = context
    action(repo, project, "start")
    repo.tick()
    claim = to_stage(repo, "plan")
    job = claim["job"]
    assert not repo.finish(
        job["id"],
        job["owner"],
        job["generation"],
        reason="Codex timed out.",
        cleaned=True,
        retryable=True,
    )
    if control in ("pause", "stop"):
        action(repo, project, control)
    elif control == "decisions":
        WorkspaceRepository(engine).save_decisions(
            project, {"version": 0, "document": "New direction"}, str(uuid4())
        )
    else:
        with Session(engine) as session, session.begin():
            if control == "connection":
                session.get(Connection, "codex").version += 1
            else:
                session.get(Cycle, claim["cycle"]["id"]).deadline = db_time(session) - timedelta(
                    seconds=1
                )
    make_retry_ready(engine, job["id"])
    assert repo.claim("codex", "replacement") is None
    if control == "pause":
        action(repo, project, "resume")
        assert repo.claim("codex", "replacement")["job"]["id"] == job["id"]


@pytest.mark.parametrize(
    "guard",
    ["cleanup", "calls", "short_deadline", "permanent", "lease", "recorded_failure"],
)
def test_codex_retry_never_bypasses_cleanup_budgets_or_nontransient_errors(context, guard):
    engine, repo, project = context
    action(repo, project, "start")
    repo.tick()
    claim = to_stage(repo, "plan")
    job = claim["job"]
    with Session(engine) as session, session.begin():
        cycle = session.get(Cycle, claim["cycle"]["id"])
        saved = session.get(Job, job["id"])
        if guard == "calls":
            cycle.model_calls = cycle.config["max_model_calls"]
        elif guard == "short_deadline":
            cycle.deadline = db_time(session) + timedelta(seconds=20)
        elif guard == "lease":
            saved.lease_until = db_time(session) - timedelta(seconds=1)
        elif guard == "recorded_failure":
            saved.reason = "Invalid token usage"

    def fail():
        return repo.finish(
            job["id"],
            job["owner"],
            job["generation"],
            reason="Codex timed out.",
            cleaned=guard != "cleanup",
            retryable=guard != "permanent",
        )

    if guard == "cleanup":
        with pytest.raises(ValueError, match="cleanup"):
            fail()
        assert RunRepository(engine).capacity()["occupied"] == 1
    else:
        assert not fail()
    with Session(engine) as session:
        assert "codex_retry_history" not in session.get(Job, job["id"]).checkpoint
    assert repo.claim("codex", "replacement") is None


def test_codex_transient_retry_retains_successful_siblings_and_aggregates_once(context):
    engine, repo, project = context
    files = parallel_setup(engine, repo, project)
    claims = [repo.claim("codex", "parallel-owner") for _ in range(3)]

    def change(claim):
        path = claim["job"]["task"]["paths"][0]
        return {
            "result": {
                "summary": path,
                "files": [{"path": p, "content": files[p]} for p in claim["job"]["task"]["paths"]],
            }
        }

    failed = claims[-1]["job"]
    assert repo.progress(failed["id"], failed["owner"], failed["generation"], tokens=41)
    assert not repo.finish(
        failed["id"],
        failed["owner"],
        failed["generation"],
        reason="Codex timed out.",
        cleaned=True,
        retryable=True,
    )
    for claim in claims[:-1]:
        assert finish(repo, claim, change(claim))
    assert repo.claim("runner", "verify") is None
    make_retry_ready(engine, failed["id"])
    retry = DevelopmentRepository(engine).claim("codex", "replacement")
    assert retry["job"]["id"] == failed["id"]
    assert repo.progress(failed["id"], "replacement", retry["job"]["generation"], tokens=19)
    assert finish(repo, retry, change(retry))
    verify = repo.claim("runner", "verify")
    assert verify["cycle"]["context"]["candidate"] == files
    assert verify["cycle"]["tokens"] == 60
    jobs = repo.snapshot(project)["cycles"][0]["jobs"]
    assert sum(j["stage"] == "verify" for j in jobs) == 1
    assert all(
        j["generation"] == 1 for j in jobs if j["stage"] == "develop" and j["id"] != failed["id"]
    )


@pytest.mark.parametrize("stage", ["issue", "publish", "deploy"])
def test_automatic_codex_retry_cannot_repeat_external_writes(context, stage):
    engine, repo, project = context
    action(repo, project, "start")
    repo.tick()
    claim = to_stage(repo, stage)
    job = claim["job"]
    assert not repo.finish(
        job["id"],
        job["owner"],
        job["generation"],
        reason="External outcome unconfirmed.",
        cleaned=True,
        retryable=True,
    )
    assert repo.snapshot(project)["loop"]["state"] == "attention"
    with Session(engine) as session:
        assert "codex_retry_history" not in session.get(Job, job["id"]).checkpoint
    assert repo.claim(job["consumer"], "replacement") is None


def test_legacy_config_without_codex_timeout_executes_with_timeout_disabled(context):
    from threading import Event
    from types import SimpleNamespace

    from devloop.integrations.development_jobs import perform
    from devloop.storage.development_models import DevelopmentLoop as Loop

    engine, repo, project = context
    with Session(engine) as session, session.begin():
        loop = session.get(Loop, project)
        loop.config = {k: v for k, v in loop.config.items() if k != "codex_timeout_minutes"}
    action(repo, project, "start")
    repo.tick()
    claim = to_stage(repo, "plan")
    assert "codex_timeout_minutes" not in claim["cycle"]["config"]

    def generate(*args, **kwargs):
        assert kwargs["timeout_seconds"] is None
        args[-1].model_usage(21)
        return output(claim)

    perform(SimpleNamespace(generate=generate), repo, claim, claim["job"]["owner"], Event())
    cycle = repo.snapshot(project)["cycles"][0]
    assert cycle["codex_timeout_minutes"] is None
    assert next(j for j in cycle["jobs"] if j["stage"] == "plan")["state"] == "succeeded"


def test_legacy_five_task_batch_drains_at_three_without_losing_peers(context):
    """An upgrade must throttle existing assignments, not discard their work."""
    engine, repo, project = context
    files = parallel_setup(engine, repo, project)
    with Session(engine) as session, session.begin():
        cycle = session.scalar(select(Cycle).where(Cycle.project_id == project))
        cycle.config = {**cycle.config, "parallel_developers": 5}
        cycle.context = {**cycle.context, "parallel_developers": 5}
        sequence = max(
            j.sequence for j in session.scalars(select(Job).where(Job.cycle_id == cycle.id))
        )
        for offset in (1, 2):
            path = f"legacy{offset}.mjs"
            files[path] = f"export const value = {offset};"
            session.add(
                Job(
                    cycle_id=cycle.id,
                    sequence=sequence + offset,
                    stage="develop",
                    consumer="codex",
                    batch=cycle.iteration,
                    task={"title": path, "instruction": "Legacy outcome", "paths": [path]},
                    ready_at=db_time(session),
                )
            )
    with ThreadPoolExecutor(max_workers=5) as pool:
        claims = list(pool.map(lambda i: repo.claim("codex", f"owner-{i}"), range(5)))
    active = [claim for claim in claims if claim]
    assert len(active) == 3
    assert repo.claim("codex", "overflow") is None
    job = active[0]["job"]
    with Session(engine) as session, session.begin():
        session.get(Job, job["id"]).state = "reaping"
    assert repo.claim("codex", "cleanup-pending") is None
    with Session(engine) as session, session.begin():
        session.get(Job, job["id"]).state = "running"

    def complete(claim):
        paths = claim["job"]["task"]["paths"]
        assert finish(
            repo,
            claim,
            {
                "result": {
                    "summary": "Completed legacy outcome",
                    "files": [{"path": path, "content": files[path]} for path in paths],
                }
            },
        )

    complete(active.pop())
    replacement = repo.claim("codex", "fourth")
    assert replacement and repo.claim("codex", "fifth") is None
    complete(replacement)
    replacement = repo.claim("codex", "fifth")
    assert replacement
    complete(replacement)
    assert repo.claim("runner", "too-early") is None
    for claim in active:
        complete(claim)
    verify = repo.claim("runner", "combined")
    assert verify["cycle"]["context"]["candidate"] == files


def test_legacy_saved_limit_is_effective_in_api_and_next_cycle_without_rewriting_history(context):
    from devloop.storage.development_models import DevelopmentLoop as Loop
    from devloop.workflow.development_contracts import DevelopmentSnapshot

    engine, repo, project = context
    with Session(engine) as session, session.begin():
        loop = session.get(Loop, project)
        loop.config = {**loop.config, "parallel_developers": 5}
    snapshot = DevelopmentSnapshot(**repo.snapshot(project))
    assert snapshot.loop.config["parallel_developers"] == 5
    assert snapshot.loop.model_dump()["effective_parallel_developers"] == 3
    action(repo, project, "start")
    repo.tick()
    plan = to_stage(repo, "plan")
    assert plan["cycle"]["config"]["parallel_developers"] == 3
    assert plan["cycle"]["context"]["parallel_developers"] == 3
    assert plan["cycle"]["context"]["project_guidance_version"] == 1
    assert repo.snapshot(project)["loop"]["config"]["parallel_developers"] == 5


def test_latest_release_and_suggestions_survive_more_than_thirty_failed_attempts(context):
    from devloop.storage.development_models import DevelopmentLoop as Loop

    engine, repo, project = context
    action(repo, project, "start")
    repo.tick()
    review = to_stage(repo, "review")
    result = output(review)
    result["result"]["follow_ups"] = ["Offer a second garden later"]
    assert finish(repo, review, result)
    deployed = to_stage(repo, "deploy")
    assert finish(repo, deployed, output(deployed))
    with Session(engine) as session, session.begin():
        released = session.get(Cycle, deployed["cycle"]["id"])
        for number in range(2, 34):
            session.add(
                Cycle(
                    project_id=project,
                    number=number,
                    state="cancelled",
                    stage="analyse",
                    objective=released.objective,
                    instruction="",
                    template_id=released.template_id,
                    config=released.config,
                    deadline=released.deadline,
                    context={"review": {"follow_ups": ["Never promote unshipped suggestions"]}},
                )
            )
        session.get(Loop, project).cycle_count = 33
    snapshot = repo.snapshot(project)
    assert len(snapshot["cycles"]) == 30
    assert all(cycle["number"] > 1 for cycle in snapshot["cycles"])
    assert snapshot["latest_release"]["number"] == 1
    repo.tick()
    next_cycle = to_stage(repo, "plan")["cycle"]
    assert next_cycle["context"]["deferred_improvements"] == ["Offer a second garden later"]


@pytest.mark.parametrize("state", ["stopped", "running", "paused", "attention"])
def test_remove_limits_is_project_scoped_idempotent_and_preserves_saved_work(context, state):
    engine, repo, project = context
    if state != "stopped":
        action(repo, project, "start")
        repo.tick()
        claim = to_stage(repo, "develop")
        if state == "attention":
            job = claim["job"]
            repo.finish(job["id"], job["owner"], job["generation"], reason="Temporary interruption")
        elif state == "paused":
            action(repo, project, "pause")
    before = repo.snapshot(project)
    data = {"action": "remove_limits", "version": before["loop"]["version"]}
    key = str(uuid4())
    saved = repo.action(project, data, key)
    assert repo.action(project, data, key) == saved
    assert saved["state"] == state and saved["config"]["unlimited"] is True
    assert saved["config"]["codex_timeout_minutes"] is None
    assert saved["config"]["repository"] == before["loop"]["config"]["repository"]
    with pytest.raises(WorkspaceError):
        repo.action(project, data, str(uuid4()))  # Stale version cannot replay a new write.
    after = repo.snapshot(project)
    if before["cycles"]:
        previous, current = before["cycles"][0], after["cycles"][0]
        for field in ("id", "context", "jobs", "state", "tokens", "model_calls", "iteration"):
            assert current[field] == previous[field]
        assert (
            current["deadline"] is None
            and current["attempt_limit"] == current["model_call_limit"] == 0
        )
        if state == "attention":
            assert after["reconcile_available"]
    else:
        assert after["cycles"] == []  # Changing policy never starts work.
        action(repo, project, "start")
        repo.tick()
        assert repo.snapshot(project)["cycles"][0]["deadline"] is None


def test_unlimited_legacy_cycle_runs_past_deadline_calls_and_sql_iteration_ceiling(context):
    from devloop.storage.models import LoopSettings

    engine, repo, project = context
    action(repo, project, "start")
    repo.tick()
    claim = to_stage(repo, "verify")
    with Session(engine) as session, session.begin():
        cycle = session.get(Cycle, claim["cycle"]["id"])
        cycle.deadline = db_time(session) - timedelta(days=1)
        cycle.model_calls = cycle.config["max_model_calls"] + 100
        cycle.config = {**cycle.config, "stop_on_failure": False}
        session.get(LoopSettings, project).stop_on_failure = False
    action(repo, project, "remove_limits")
    repo.tick()
    assert repo.snapshot(project)["loop"]["state"] == "running"
    assert finish(repo, claim, {**output(claim), "passed": False}, cleaned=True)
    with Session(engine) as session, session.begin():
        cycle = session.get(Cycle, claim["cycle"]["id"])
        cycle.iteration = 101
    retry = repo.claim("codex", "beyond-budget")
    assert retry and retry["cycle"]["model_calls"] > 100
    job = retry["job"]
    assert repo.progress(job["id"], job["owner"], job["generation"], tokens=9999999)
    repaired = output(retry)
    next(file for file in repaired["result"]["files"] if file["path"] == "index.html")[
        "content"
    ] += "<!-- repair -->"
    assert finish(repo, retry, repaired)
    verification = repo.claim("runner", "verify-again")
    assert verification and verification["cycle"]["iteration"] == 101
    assert repo.claim("github", "must-wait") is None
    action(repo, project, "stop")
    assert not repo.progress(
        verification["job"]["id"], "verify-again", verification["job"]["generation"]
    )


def test_unlimited_expired_candidate_reconciles_without_losing_usage_or_peer_outputs(context):
    engine, repo, project = context
    action(repo, project, "start")
    repo.tick()
    claim = to_stage(repo, "develop")
    with Session(engine) as session, session.begin():
        cycle = session.get(Cycle, claim["cycle"]["id"])
        cycle.deadline = db_time(session) - timedelta(seconds=1)
    repo.tick()  # The legacy bounded policy stops and requires cleanup.
    job = claim["job"]
    repo.codex_cleaned(job["id"], job["owner"], job["generation"])
    assert repo.snapshot(project)["loop"]["state"] == "attention"
    action(repo, project, "remove_limits")
    assert repo.snapshot(project)["reconcile_available"]
    action(repo, project, "reconcile")
    retry = repo.claim("codex", "resumed")
    assert retry["job"]["id"] == job["id"]
    assert retry["cycle"]["id"] == claim["cycle"]["id"]
    assert retry["cycle"]["context"] == claim["cycle"]["context"]
    assert finish(repo, retry, output(retry))
    assert repo.claim("runner", "checks-required")


def test_unlimited_transient_retry_still_obeys_pause_and_usage_accounting(context):
    engine, repo, project = context
    action(repo, project, "remove_limits")
    action(repo, project, "start")
    repo.tick()
    claim = to_stage(repo, "plan")
    job = claim["job"]
    assert repo.progress(job["id"], job["owner"], job["generation"], tokens=1000)
    assert not repo.finish(
        job["id"],
        job["owner"],
        job["generation"],
        reason="Codex timed out.",
        cleaned=True,
        retryable=True,
    )
    make_retry_ready(engine, job["id"])
    action(repo, project, "pause")
    assert repo.claim("codex", "paused") is None
    action(repo, project, "resume")
    retry = repo.claim("codex", "resumed")
    assert retry["job"]["id"] == job["id"]
    assert retry["cycle"]["tokens"] == 1000 and retry["cycle"]["deadline"] is None


def test_failed_parallel_batch_becomes_one_repair_owner_across_all_files(context):
    from devloop.storage.models import LoopSettings
    from devloop.workflow.development import model_context

    engine, repo, project = context
    with Session(engine) as session, session.begin():
        session.get(LoopSettings, project).stop_on_failure = False
    files = parallel_setup(engine, repo, project)
    for _ in range(3):
        claim = repo.claim("codex", "developer")
        assert claim["job"]["stage"] == "develop"
        assert finish(
            repo,
            claim,
            {
                "result": {
                    "summary": "Implement owned files",
                    "files": [
                        {"path": path, "content": files[path]}
                        for path in claim["job"]["task"]["paths"]
                    ],
                }
            },
        )
    check = repo.claim("runner", "verify")
    assert finish(
        repo,
        check,
        {
            "source_digest": digest(files),
            "passed": False,
            "checks": [
                {
                    "name": "Node",
                    "exit_code": 1,
                    "output": "long log omitted",
                    "failures": ["not ok 3 - UI and renderer disagree"],
                }
            ],
        },
        cleaned=True,
    )
    # Restart persistence keeps a single unrestricted correction, even though
    # original developers owned disjoint UI, renderer and test paths.
    repo = DevelopmentRepository(engine)
    repair = repo.claim("codex", "repair-owner")
    assert repair["job"]["stage"] == "develop" and repair["job"]["task"] == {}
    assert repair["cycle"]["iteration"] == 2
    assert repo.claim("codex", "unexpected-peer") is None
    model = model_context(repair["cycle"], repair["job"]["task"])
    assert model["repair_ownership"] and model["peer_tasks"] == []
    assert "UI and renderer disagree" in str(model["correction"])
    modified = {
        "index.html": "<main><button>Fixed</button></main>",
        "scene.mjs": "export const scene = 2;",
        "new.test.mjs": "new regression",
    }
    assert finish(
        repo,
        repair,
        {
            "result": {
                "summary": "Fix integrated cause",
                "files": [{"path": path, "content": value} for path, value in modified.items()],
            }
        },
    )
    verify = repo.claim("runner", "recheck")
    assert verify["cycle"]["context"]["candidate"] == {**files, **modified}
    assert "review" not in verify["cycle"]["context"]
    assert repo.claim("github", "cannot-release") is None
    assert finish(
        repo,
        verify,
        {**output(verify), "source_digest": digest({**files, **modified})},
        cleaned=True,
    )
    review = repo.claim("codex", "review")
    assert review["job"]["stage"] == "review"


def test_unchanged_repair_is_explicit_and_reconciles_without_losing_candidate(context):
    from devloop.storage.models import LoopSettings

    engine, repo, project = context
    with Session(engine) as session, session.begin():
        session.get(LoopSettings, project).stop_on_failure = False
    action(repo, project, "start")
    repo.tick()
    verify = to_stage(repo, "verify")
    assert finish(
        repo,
        verify,
        {
            "source_digest": digest(FILES),
            "passed": False,
            "checks": [{"name": "Node", "exit_code": 1, "output": "still broken"}],
        },
        cleaned=True,
    )
    repair = repo.claim("codex", "repair")
    assert not finish(repo, repair, {"result": {"summary": "No change", "files": []}})
    repo = DevelopmentRepository(engine)
    snapshot = repo.snapshot(project)
    assert snapshot["loop"]["state"] == "attention"
    assert "unchanged candidate" in snapshot["loop"]["reason"]
    assert snapshot["reconcile_available"]
    assert repo.claim("runner", "no-identical-recheck") is None
    assert repo.claim("github", "no-release") is None
    action(repo, project, "reconcile")
    retried = repo.claim("codex", "repair-again")
    assert retried["job"]["id"] == repair["job"]["id"]
    assert retried["cycle"]["context"]["candidate"] == FILES
    assert "still broken" in str(retried["cycle"]["context"]["correction"])
    changed = {**FILES, "index.html": "<main><button>Fixed</button></main>"}
    assert finish(
        repo,
        retried,
        {
            "result": {
                "summary": "Actual repair",
                "files": [{"path": "index.html", "content": changed["index.html"]}],
            }
        },
    )
    check = repo.claim("runner", "new-check")
    assert check["cycle"]["context"]["candidate"] == changed
    assert "verify" not in check["cycle"]["context"]
