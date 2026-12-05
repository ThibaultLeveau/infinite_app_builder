"""Durable loop authorization, replay, stop/recovery and unlimited corrections."""

import hashlib
import os
import re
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
from fastapi.testclient import TestClient
from source_fixture import seed
from sqlalchemy import event, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from devloop.execution.docker import Sandbox
from devloop.integrations.common import Cancelled
from devloop.integrations.loop_jobs import Progress
from devloop.settings import Settings
from devloop.storage.connections_models import Connection
from devloop.storage.database import db_time, make_engine
from devloop.storage.models import Cycle, Heartbeat, Job, Project, ToolCall
from devloop.storage.projects import ProjectRepository
from devloop.storage.projects import current as current_cycle
from devloop.storage.workspace import WorkspaceError
from devloop.web.app import create_app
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


def test_progress_leases_and_usage_do_not_transfer_source_artifacts(loop, tmp_path):
    repo, project = loop
    claim = develop(repo, project)
    job = claim["job"]
    args = job["id"], job["owner"], job["generation"]
    files = {"index.html": "synthetic source artifact\n" * 100000}
    with Session(repo.engine) as session, session.begin():
        cycle = session.get(Cycle, claim["cycle"]["id"])
        cycle.number = 4
        cycle.context = {**cycle.context, "source": files, "candidate": files, "priority": "Play"}
        session.flush()
        for number in (1, 2, 3):
            released = Cycle(
                project_id=project["id"],
                number=number,
                state="released",
                phase="deploy",
                objective="Synthetic",
                feature=f"Feature {number}",
                config={},
                tokens=1000000,
                released_at=db_time(session),
                context={
                    "source": files,
                    "candidate": files,
                    "deploy": {"revision": str(number) * 40, "url": "https://example.invalid"},
                    "publish": {"url": f"https://example.invalid/pr/{number}"},
                },
            )
            session.add(released)
            session.flush()
            for stage, consumer in (("publish", "github"), ("deploy", "ssh")):
                session.add(
                    Job(
                        cycle_id=released.id,
                        stage=stage,
                        consumer=consumer,
                        state="completed",
                        output=released.context[stage],
                    )
                )

    def no_artifact_transfer(conn, cursor, statement, parameters, context, executemany):
        # Bound actual database traffic instead of a wall-clock assertion that
        # would itself fail on a CPU-starved host. Active metadata projections are
        # allowed; history must not decompress artifacts to read small receipts.
        if statement.startswith("SELECT"):
            assert not re.search(r"cycles\.context(?:\s+AS\s+\w+)?\s*[,\n]", statement)
            if "cycles.context" in statement:
                assert "released" not in parameters.values(), "Historical artifacts decompressed"
        if statement.startswith("UPDATE cycles"):
            for value in parameters.values():
                data = getattr(value, "obj", None)
                assert not isinstance(data, dict) or "source" not in data

    event.listen(repo.engine, "before_cursor_execute", no_artifact_transfer)
    try:
        repo.tick()
        assert repo.progress(*args, thread="large-goal", goal="active")
        for tokens in (100, 100, 90, 130):
            assert repo.progress(*args, tokens=tokens, usage_thread="large-goal")
        assert not repo.progress(job["id"], "stale-owner", job["generation"], tokens=999)
        progress = repo.snapshot(project["id"])
        assert progress["cycle"] == 4 and progress["cycle_priority"] == "Play"
        assert progress["working"] and progress["tokens"] == 3000130
        assert [r["number"] for r in progress["releases"]] == [3, 2, 1]
        assert progress["releases"][0]["revision"] == "3" * 40
        assert progress["releases"][0]["pull_request"] == "https://example.invalid/pr/3"
        settings = Settings(_env_file=None, environment="test", docs_dir=tmp_path)
        with TestClient(create_app(settings)) as client:
            assert client.get(f"/projects/{project['id']}").status_code == 200
            data = client.get(f"/api/v1/projects/{project['id']}/progress").json()
            assert data["tokens"] == 3000130 and len(data["releases"]) == 3
        call = repo.tool_request(*args, "tool", "run", {"command": "write synthetic files"})
    finally:
        event.remove(repo.engine, "before_cursor_execute", no_artifact_transfer)

    # Actual execution still receives its complete saved workspace on claim.
    running = repo.claim_tool("runner")
    assert running["cycle"]["context"]["candidate"] == files
    replacement = {"index.html": "<main>Updated</main>"}
    event.listen(repo.engine, "before_cursor_execute", no_artifact_transfer)
    try:
        assert repo.tool_progress(call["id"], "runner")
        repo.finish_tool(call["id"], "runner", {"success": True}, replacement)
        switch(repo, project, False)
        assert not repo.progress(*args)
    finally:
        event.remove(repo.engine, "before_cursor_execute", no_artifact_transfer)
    with Session(repo.engine) as session:
        cycle = session.get(Cycle, claim["cycle"]["id"])
        assert cycle.context["source"] == files
        assert cycle.context["candidate"] == replacement
        assert cycle.context["usage"] == {"large-goal": 130}
        assert cycle.context["priority"] == "Play"
        assert cycle.thread_id == "large-goal" and cycle.tokens == 130


def test_priority_atomic_consumption_failure_and_concurrent_save(loop, monkeypatch):
    repo, project = loop

    def save(priority):
        return repo.set_next_loop_priority(
            project["id"],
            {"priority": priority, "version": repo.project(project["id"])["version"]},
            str(uuid4()),
        )

    save("One race")
    switch(repo, project, True)
    # A queue failure must roll back both the cycle and consumption.
    with monkeypatch.context() as patch:

        def fail(*args):
            raise RuntimeError("Synthetic enqueue failure")

        patch.setattr("devloop.storage.projects.enqueue", fail)
        with pytest.raises(RuntimeError, match="Synthetic"):
            repo.tick()
    assert repo.snapshot(project["id"])["cycle"] is None
    assert repo.project(project["id"])["next_loop_priority"] == "One race"
    with Session(repo.engine) as session, session.begin():
        session.get(Connection, "codex").status = "disconnected"
    repo.tick()
    assert not repo.project(project["id"])["enabled"]
    assert repo.project(project["id"])["next_loop_priority"] == "One race"
    with Session(repo.engine) as session, session.begin():
        session.get(Connection, "codex").status = "connected"
    switch(repo, project, True)
    version = repo.project(project["id"])["version"]

    def replace():
        try:
            return repo.set_next_loop_priority(
                project["id"], {"priority": "Another race", "version": version}, str(uuid4())
            )
        except WorkspaceError as error:
            assert error.code == "conflict"
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        saving = pool.submit(replace)
        ticking = pool.submit(repo.tick)
        saved = saving.result()
        ticking.result()
    progress = repo.snapshot(project["id"])
    assert progress["cycle_priority"] == ("Another race" if saved else "One race")
    assert progress["next_loop_priority"] == ""
    # A broker restart recovers the same immutable input, without a new cycle.
    claim = repo.claim("github", "old-publisher")
    repo.recover("github", "new-publisher")
    resumed = repo.claim("github", "new-publisher")
    assert resumed["cycle"] == claim["cycle"]
    assert resumed["cycle"]["context"]["priority"] == progress["cycle_priority"]


def test_priority_progress_is_consistent_during_consumption(loop, monkeypatch):
    repo, project = loop
    repo.set_next_loop_priority(
        project["id"], {"priority": "A race", "version": project["version"]}, str(uuid4())
    )
    switch(repo, project, True)
    project_read, consumed = threading.Event(), threading.Event()
    reader = threading.get_ident()

    def interleaved(session, identity):
        if threading.get_ident() != reader:
            # snapshot() has read Project, but not Cycle yet. Commit consumption
            # from a second connection before allowing the remaining reads.
            project_read.set()
            assert consumed.wait(10)
        return current_cycle(session, identity)

    with monkeypatch.context() as patch, ThreadPoolExecutor(max_workers=1) as pool:
        patch.setattr("devloop.storage.projects.current", interleaved)
        reading = pool.submit(repo.snapshot, project["id"])
        try:
            assert project_read.wait(10)
            repo.tick()
        finally:
            consumed.set()
        before = reading.result(timeout=10)
    assert before["next_loop_priority"] == "A race"
    assert before["cycle"] is None and before["cycle_priority"] == ""
    after = repo.snapshot(project["id"])
    assert after["next_loop_priority"] == ""
    assert after["cycle"] == 1 and after["cycle_priority"] == "A race"
    assert after["project_version"] == before["project_version"] + 1


def test_priority_api_html_validation_conflicts_and_restart(loop, tmp_path):
    repo, project = loop
    token = "synthetic-priority-api-" + "x" * 32
    settings = Settings(
        _env_file=None,
        environment="test",
        database_url=os.environ["DEVLOOP_DATABASE_URL"],
        public_base_url="http://testserver",
        docs_dir=tmp_path,
        operator_api_token=token,
    )
    path = f"/projects/{project['id']}/next-loop-priority"
    api_path = "/api/v1" + path
    topic = '<script>alert("priority")</script>\nUne course à deux joueurs'
    with TestClient(create_app(settings)) as client:

        def put(priority, version, key=None):
            return client.put(
                api_path,
                json={"priority": priority, "version": version},
                headers={"X-DevLoop-Api-Key": token, "Idempotency-Key": key or str(uuid4())},
            )

        for invalid in ("x" * 4001, "bad\x00input", None, 123):
            assert put(invalid, 1).status_code == 422
        assert repo.project(project["id"])["next_loop_priority"] == ""
        key = str(uuid4())
        response = put("  " + topic + "  ", 1, key)
        assert response.status_code == 200, response.text
        saved = response.json()
        assert saved["next_loop_priority"] == topic and not saved["enabled"]
        assert saved["objective"] == project["objective"]
        assert put("  " + topic + "  ", 1, key).json() == saved
        assert put("Different topic", saved["version"], key).status_code == 409
        assert put("Stale edit", 1).status_code == 409
        page = client.get(f"/projects/{project['id']}")
        assert topic not in page.text and "&lt;script&gt;" in page.text
        csrf = re.search(r'name="_csrf" value="([^"]+)"', page.text)[1]
        fields = {"_csrf": csrf, "_key": str(uuid4()), "version": 1, "priority": topic}
        error = client.post(path, data=fields, headers={"Origin": "http://testserver"})
        assert error.status_code == 409
        assert "&lt;script&gt;" in error.text and 'role="alert"' in error.text
        assert re.search(r'name="version" value="1"', error.text)
        invalid = client.post(
            path,
            data={**fields, "priority": "x" * 4001},
            headers={"Origin": "http://testserver"},
        )
        assert invalid.status_code == 422 and "x" * 4001 in invalid.text
        # Clear through HTML using the same persisted application operation.
        cleared = client.post(
            path,
            data={**fields, "version": saved["version"], "priority": " \n "},
            headers={"Origin": "http://testserver"},
            follow_redirects=False,
        )
        assert cleared.status_code == 303
        assert repo.project(project["id"])["next_loop_priority"] == ""
        # Saving while enabled never changes the active feature or stops the job.
        claim = develop(repo, project)
        version = repo.project(project["id"])["version"]
        assert put(topic, version).status_code == 200
        snapshot = repo.snapshot(project["id"])
        assert snapshot["enabled"] and snapshot["working"]
        assert snapshot["feature"] == claim["cycle"]["feature"]
        assert snapshot["cycle_priority"] == "" and snapshot["next_loop_priority"] == topic
    with TestClient(create_app(settings)) as restarted:
        data = restarted.get(f"/api/v1/projects/{project['id']}/progress").json()
        assert data["next_loop_priority"] == topic
        assert data["cycle"] == 1 and data["cycle_priority"] == ""


def test_priority_migration_preserves_existing_cycle_and_connections(loop):
    repo, project = loop
    claim = develop(repo, project)
    config = Config("alembic.ini")
    # Emulate an existing 0011 installation with active work and connection rows.
    command.downgrade(config, "0011_single_goal_loop")
    with repo.engine.connect() as conn:
        before = {
            table: conn.execute(
                text(f"SELECT row_to_json(t)::text FROM {table} t ORDER BY 1")
            ).all()
            for table in ("projects", "cycles", "loop_jobs", "connections", "mutations")
        }
    command.upgrade(config, "head")
    with repo.engine.connect() as conn:
        for table, rows in before.items():
            expression = (
                "(to_jsonb(t) - 'next_loop_priority')::text"
                if table == "projects"
                else "row_to_json(t)::text"
            )
            after = conn.execute(text(f"SELECT {expression} FROM {table} t ORDER BY 1")).all()
            import json

            assert [json.loads(row[0]) for row in after] == [json.loads(row[0]) for row in rows]
    assert repo.project(project["id"])["next_loop_priority"] == ""
    with Session(repo.engine) as session:
        assert session.get(Project, project["id"]).enabled
        assert session.get(Job, claim["job"]["id"]).state == "running"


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
    priority_key = str(uuid4())
    priority_data = {"priority": "A playable garden", "version": project["version"]}
    with ThreadPoolExecutor(max_workers=4) as pool:
        priorities = list(
            pool.map(
                lambda _: repo.set_next_loop_priority(project["id"], priority_data, priority_key),
                range(4),
            )
        )
    assert all(p == priorities[0] for p in priorities)
    project = priorities[0]
    key, data = str(uuid4()), {"enabled": True, "version": project["version"]}
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: repo.switch(project["id"], data, key), range(4)))
        list(pool.map(lambda _: repo.tick(), range(4)))
    assert len({r["version"] for r in results}) == 1
    for number in (1, 2, 3):
        progress = repo.snapshot(project["id"])
        expected_priority = {1: "A playable garden", 2: "Two-player race", 3: ""}[number]
        assert progress["cycle_priority"] == expected_priority
        assert progress["next_loop_priority"] == ""
        if number == 1:
            # A lost save response must not requeue an already consumed priority.
            assert (
                repo.set_next_loop_priority(project["id"], priority_data, priority_key) == project
            )
            assert repo.project(project["id"])["next_loop_priority"] == ""
            with pytest.raises(WorkspaceError, match="changed"):
                repo.set_next_loop_priority(project["id"], priority_data, str(uuid4()))
            # A new subject during this cycle belongs to the following cycle only.
            repo.set_next_loop_priority(
                project["id"],
                {"priority": "Two-player race", "version": progress["project_version"]},
                str(uuid4()),
            )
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
            assert claim["cycle"]["context"]["priority"] == expected_priority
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
    repo.set_next_loop_priority(
        project["id"], {"priority": "Mowing", "version": project["version"]}, str(uuid4())
    )
    claim = develop(repo, project)
    repo.set_next_loop_priority(
        project["id"],
        {"priority": "Race", "version": repo.project(project["id"])["version"]},
        str(uuid4()),
    )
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
    assert resumed["cycle"]["context"]["priority"] == "Mowing"
    assert repo.project(project["id"])["next_loop_priority"] == "Race"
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
        assert correction["cycle"]["context"]["priority"] == "Mowing"
        assert repo.project(project["id"])["next_loop_priority"] == "Race"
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
