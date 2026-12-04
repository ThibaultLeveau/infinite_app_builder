"""Durable loop authorization, replay, stop/recovery and unlimited corrections."""

import hashlib
import os
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from source_fixture import seed
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from devloop.execution.docker import Sandbox
from devloop.integrations.common import Cancelled
from devloop.integrations.loop_jobs import Progress
from devloop.settings import Settings
from devloop.storage.connections_models import Connection
from devloop.storage.database import db_time, make_engine
from devloop.storage.models import Cycle, Heartbeat, Job, ToolCall
from devloop.storage.projects import ProjectRepository
from devloop.storage.workspace import WorkspaceError
from devloop.workflow.loop import digest

pytestmark = pytest.mark.integration


@pytest.fixture
def loop(monkeypatch):
    url = os.environ.get("DEVLOOP_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Run make integration")
    assert make_url(url).database == "devloop_test"
    monkeypatch.setenv("DEVLOOP_DATABASE_URL", url)
    command.upgrade(Config("alembic.ini"), "head")
    engine = make_engine(Settings(_env_file=None, database_url=url))
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE projects, connections, connection_jobs, mutations CASCADE"))
    evidence = seed(engine)
    with Session(engine) as session, session.begin():
        session.add(Connection(kind="codex", status="connected", config={"model": "synthetic"}))
    repo = ProjectRepository(engine)
    project = repo.save_project({"name": "Synthetic loop", **evidence}, str(uuid4()))
    yield repo, project
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE projects, connections, connection_jobs, mutations CASCADE"))
    engine.dispose()


def switch(repo, project, enabled):
    latest = repo.project(project["id"])
    return repo.switch(
        project["id"], {"enabled": enabled, "version": latest["version"]}, str(uuid4())
    )


def finish(repo, claim, output):
    job = claim["job"]
    repo.finish(job["id"], job["owner"], job["generation"], output=output)


def develop(repo, project):
    switch(repo, project, True)
    repo.tick()
    snapshot = repo.claim("github", "publisher")
    finish(repo, snapshot, {"source": {}, "base_sha": "a" * 40, "base_branch": "main"})
    planning = repo.claim("codex", "connector")
    finish(repo, planning, {"feature": "Create a playable garden"})
    return repo.claim("codex", "connector")


def test_actual_runner_keeps_workspace_recovers_container_loss_and_stops(loop, tmp_path):
    image = os.environ.get("DEVLOOP_RUNNER_IMAGE")
    if not image:
        pytest.skip("Run make integration")
    repo, project = loop
    claim = develop(repo, project)
    path = tmp_path / "runner.log"
    pool_id = hashlib.sha256(os.environ["DEVLOOP_DATABASE_URL"].encode()).hexdigest()[:20]
    sandbox = Sandbox(image, pool_id)
    with Session(repo.engine) as session:
        previous = session.scalar(select(Heartbeat.identity).where(Heartbeat.kind == "runner"))
    runner = None
    try:
        with path.open("w") as log:
            runner = subprocess.Popen(
                [sys.executable, "-m", "devloop.runner"], stdout=log, stderr=log
            )
        deadline = time.monotonic() + 120

        def healthy():
            assert runner.poll() is None, path.read_text()
            assert time.monotonic() < deadline, path.read_text()

        def wait_until(predicate):
            while not predicate():
                healthy()
                time.sleep(0.1)

        def started():
            with Session(repo.engine) as session:
                row = session.get(Heartbeat, "runner")
                return row is not None and row.identity != previous

        wait_until(started)
        progress = Progress(repo, claim, claim["job"]["owner"], threading.Event())
        original_check = progress.check

        def check():
            healthy()
            original_check()

        progress.check = check
        result = progress.tool(
            "run",
            {
                "command": 'python -c "from pathlib import Path; '
                "Path('large.txt').write_text('synthetic text 0123456789\\n' * 100000)\"; "
                "printf 'alive' >/tmp/marker; sleep 600 >/tmp/background.log 2>&1 & "
                "echo $! >/tmp/background.pid"
            },
        )
        assert result["success"], result
        for _ in range(4):
            result = progress.tool(
                "run",
                {
                    "command": "test $(cat /tmp/marker) = alive && "
                    "kill -0 $(cat /tmp/background.pid) && printf 'saved' > notes.txt"
                },
            )
            assert result["success"], result
        # A target can exit its own container. Cleanup must be idempotent and must
        # not crash the broker or prevent restoration of completed-command files.
        result = progress.tool("run", {"command": "kill -KILL $(cat /proc/1/task/1/children)"})
        assert not result["success"], result
        healthy()
        result = progress.tool(
            "run",
            {
                "command": "test ! -e /tmp/marker && test $(cat notes.txt) = saved "
                "&& test -s large.txt"
            },
        )
        assert result["success"], result
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(progress.tool, "run", {"command": "sleep 600"}, "long-command")

            def running():
                with Session(repo.engine) as session:
                    return session.scalar(
                        select(ToolCall.id).where(
                            ToolCall.call_key == "long-command", ToolCall.state == "running"
                        )
                    )

            wait_until(running)
            stopped = time.monotonic()
            switch(repo, project, False)
            with pytest.raises(Cancelled):
                pending.result(timeout=10)

            def cleaned():
                with Session(repo.engine) as session:
                    return not session.scalar(
                        select(ToolCall.id).where(ToolCall.state.in_(("queued", "running")))
                    )

            wait_until(cleaned)
            assert time.monotonic() - stopped < 10
        healthy()
        # Exercise absence with the installed Docker CLI, not a mocked error string.
        sandbox.remove(claim["cycle"]["id"])
        sandbox.remove(claim["cycle"]["id"])
        assert "Runner cleanup requires service recovery" not in path.read_text()
    finally:
        if runner is not None and runner.poll() is None:
            runner.terminate()
            try:
                runner.wait(timeout=15)
            except subprocess.TimeoutExpired:
                runner.kill()
                runner.wait()
        sandbox.cleanup()


def test_concurrent_start_one_cycle_one_release_and_next_without_delay(loop):
    repo, project = loop
    key, data = str(uuid4()), {"enabled": True, "version": project["version"]}
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: repo.switch(project["id"], data, key), range(4)))
        list(pool.map(lambda _: repo.tick(), range(4)))
    assert len({r["version"] for r in results}) == 1
    for number in (1, 2):
        files = {"index.html": f"<main>Garden {number}</main>"}
        outputs = {
            "snapshot": {"source": {}, "base_sha": "a" * 40},
            "plan": {"feature": f"Garden feature {number}"},
            "develop": {"goal_status": "complete", "files": files},
            "verify": {"passed": True, "source_digest": digest(files)},
            "issue": {"number": number},
            "branch": {"name": f"feature-{number}"},
            "publish": {"url": f"https://example.invalid/pr/{number}"},
            "merge": {"merge_sha": "b" * 40},
            "deploy": {
                "ready": True,
                "https_verified": True,
                "revision": "b" * 40,
                "source_digest": digest(files),
                "url": "https://synthetic.example.invalid",
            },
        }
        for stage, consumer in (
            ("snapshot", "github"),
            ("plan", "codex"),
            ("develop", "codex"),
            ("verify", "runner"),
            ("issue", "github"),
            ("branch", "github"),
            ("publish", "github"),
            ("merge", "github"),
            ("deploy", "ssh"),
        ):
            claim = repo.claim(consumer, consumer)
            assert claim["job"]["stage"] == stage
            assert claim["cycle"]["number"] == number
            finish(repo, claim, outputs[stage])
            finish(repo, claim, outputs[stage])  # A duplicate acknowledgement is harmless.
        assert len(repo.snapshot(project["id"])["releases"]) == number
        repo.tick()  # No elapsed-time condition or cycle delay.
    with Session(repo.engine) as session:
        assert len(list(session.scalars(select(Cycle).where(Cycle.state == "active")))) == 1
    switch(repo, project, False)
    assert repo.claim("github", "publisher") is None


def test_stop_resume_same_goal_files_and_usage_and_fence_late_owner(loop):
    repo, project = loop
    claim = develop(repo, project)
    job = claim["job"]
    args = job["id"], job["owner"], job["generation"]
    assert repo.progress(*args, thread="goal-1", tokens=100, usage_thread="goal-1")
    call = repo.tool_request(*args, "tool-1", "run", {"command": "write files"})
    assert repo.tool_request(*args, "tool-1", "run", {"command": "write files"})["id"] == call["id"]
    running = repo.claim_tool("runner")
    assert running["call"]["id"] == call["id"]
    files = {"index.html": "<main>Saved</main>"}
    repo.finish_tool(call["id"], "runner", {"success": True}, files)
    switch(repo, project, False)
    assert not repo.progress(*args)
    assert repo.tool_request(*args, "late", "run", {}) is None
    repo.finish(*args, cancelled=True)
    switch(repo, project, True)
    resumed = repo.claim("codex", "replacement")
    assert resumed["cycle"]["thread_id"] == "goal-1"
    assert resumed["cycle"]["context"]["candidate"] == files
    assert resumed["job"]["generation"] == job["generation"] + 1
    assert not repo.progress(*args)
    finish(repo, claim, {"goal_status": "complete", "files": {}})
    assert repo.snapshot(project["id"])["stage"] == "develop"
    new = resumed["job"]
    assert repo.progress(
        new["id"], new["owner"], new["generation"], tokens=130, usage_thread="goal-1"
    )
    assert repo.snapshot(project["id"])["tokens"] == 130
    finish(repo, resumed, {"goal_status": "complete", "files": files})
    for _ in range(12):  # More than the former correction ceiling; no budget exhaustion.
        verify = repo.claim("runner", "runner")
        finish(
            repo,
            verify,
            {"passed": False, "source_digest": digest(files), "summary": "Fix behavior"},
        )
        correction = repo.claim("codex", "connector")
        assert correction["cycle"]["thread_id"] == "goal-1"
        assert correction["cycle"]["context"]["correction"] == "Fix behavior"
        finish(repo, correction, {"goal_status": "complete", "files": files})
    assert repo.project(project["id"])["enabled"]
    assert repo.snapshot(project["id"])["tokens"] == 130


def test_expired_lease_requires_cleanup_and_never_accepts_release_evidence(loop):
    repo, project = loop
    claim = develop(repo, project)
    job = claim["job"]
    args = job["id"], job["owner"], job["generation"]
    call = repo.tool_request(*args, "tool", "run", {})
    repo.claim_tool("runner")
    with Session(repo.engine) as session, session.begin():
        session.get(Job, job["id"]).lease_until = db_time(session) - timedelta(seconds=1)
    repo.tick()
    assert repo.claim("codex", "replacement") is None
    assert not repo.tool_progress(call["id"], "runner")
    repo.finish_tool(call["id"], "runner", {"success": True}, {"index.html": "stale"})
    repo.recover("runner", "replacement-runner")
    repo.recover("codex", "replacement")
    current = repo.claim("codex", "replacement")
    finish(repo, claim, {"goal_status": "complete", "files": {"index.html": "stale"}})
    assert current["cycle"]["context"]["candidate"] == {}
    with Session(repo.engine) as session:
        assert session.get(ToolCall, call["id"]).state == "cancelled"
    assert repo.snapshot(project["id"])["stage"] == "develop"


def test_connection_change_stops_work_and_configuration_cannot_change_while_busy(loop):
    repo, project = loop
    claim = develop(repo, project)
    with pytest.raises(WorkspaceError, match="Stop the project"):
        repo.save_project({**project, "version": 2}, str(uuid4()), project["id"])
    with Session(repo.engine) as session, session.begin():
        session.get(Connection, "github").version += 1
    repo.tick()
    assert not repo.project(project["id"])["enabled"]
    finish(repo, claim, {"goal_status": "complete", "files": {"index.html": "late"}})
    assert repo.snapshot(project["id"])["stage"] == "develop"
