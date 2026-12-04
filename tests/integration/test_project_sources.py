import os
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from github_fixture import SyntheticGitHub
from source_fixture import SSH_CONFIG, seed
from sqlalchemy import delete
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from devloop.integrations.connection_jobs import perform
from devloop.integrations.github import GitHub
from devloop.integrations.secrets import PrivateStore
from devloop.settings import Settings
from devloop.storage.connections import ConnectionRepository
from devloop.storage.connections_models import Connection, ConnectionJob, ConnectionService
from devloop.storage.database import db_time
from devloop.storage.models import Project
from devloop.web.app import create_app

pytestmark = pytest.mark.integration
TOKEN = "synthetic-source-test-" + "x" * 32


def test_source_queue_selection_persistence_expiry_fencing_and_creation(tmp_path, monkeypatch):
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
        operator_api_token=TOKEN,
    )
    app = create_app(settings)
    repo = ConnectionRepository(app.state.engine)
    store = PrivateStore(tmp_path / "github")
    api = SyntheticGitHub()
    store.save("github.json", api.app)
    provider = GitHub(store, "http://testserver", api.request)
    owner = str(uuid4())
    with Session(app.state.engine) as session, session.begin():
        for model in (ConnectionJob, Connection, ConnectionService):
            session.execute(delete(model))

    def write(client, path, body, key=None):
        return client.post(
            path,
            json=body,
            headers={"X-DevLoop-Api-Key": TOKEN, "Idempotency-Key": key or str(uuid4())},
        )

    with TestClient(app) as client:
        assert "Connect your tools first" in client.get("/projects/new").text
        assert write(client, "/api/v1/projects", {"name": "Missing"}).status_code == 422
        assert (
            write(client, "/api/v1/project-sources", {"action": "repositories"}).status_code == 422
        )
        evidence = seed(app.state.engine)
        repo.heartbeat(store.public_key(), "synthetic")
        assert (
            write(
                client, "/api/v1/project-sources", {"action": "directories", "path": "/etc"}
            ).status_code
            == 422
        )
        data = {"name": "Source integration " + str(uuid4()), **evidence}
        key = str(uuid4())
        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(
                pool.map(lambda _: write(client, "/api/v1/projects", data, key), range(3))
            )
        assert all(r.status_code == 201 for r in results), [r.text for r in results]
        assert len({r.json()["id"] for r in results}) == 1
        project = results[0].json()
        assert project["source"]["ssh"]["host_fingerprint"] == SSH_CONFIG["host_fingerprint"]
        assert project["source"]["ssh"]["directory"] == "/srv/synthetic/app"
        assert project["source"]["repository_id"] == 321
        assert write(client, "/api/v1/projects", {**data, "directory": "/etc"}).status_code == 422
        assert (
            write(
                client, "/api/v1/projects", {**data, "repository": "synthetic/forged"}
            ).status_code
            == 422
        )
        queued = write(client, "/api/v1/project-sources", {"action": "repositories"}).json()
        assert (
            write(client, "/api/v1/project-sources", {"action": "repositories"}).status_code == 409
        )
        job = repo.claim("github", owner)
        perform(provider, repo, job, owner, Event())
        completed = client.get(f"/api/v1/project-sources/{queued['id']}").json()
        assert completed["status"] == "completed", completed
        assert completed["result"]["details"]["repositories"][0]["id"] == 321
        # A source check does not rewrite global connection selection or verification.
        assert repo.snapshot()["connections"][0]["version"] == job["generation"]
        with Session(app.state.engine) as session, session.begin():
            session.get(ConnectionJob, evidence["ssh_job_id"]).finished_at = db_time(
                session
            ) - timedelta(minutes=16)
        assert write(client, "/api/v1/projects", {**data, "name": "Expired"}).status_code == 422
        # A committed receipt is still replayable when its original evidence has expired.
        assert write(client, "/api/v1/projects", data, key).json() == project
        payload = {
            "action": "create_repository",
            "name": "created-through-api",
            "visibility": "private",
        }
        creation_key = str(uuid4())
        queued = write(client, "/api/v1/project-sources", payload, creation_key)
        assert queued.status_code == 202, queued.text
        assert (
            write(client, "/api/v1/project-sources", payload, creation_key).json() == queued.json()
        )
        job = repo.claim("github", owner)
        perform(provider, repo, job, owner, Event())
        created = repo.source_job(job["id"])
        assert created["status"] == "completed", created
        assert created["result"]["attempted"]
        assert write(client, "/api/v1/project-sources", payload).status_code == 409
        # Timeout after a remote write is visible, durable and cannot be resubmitted.
        api.fail_after = "create"
        payload["name"] = "ambiguous-api"
        queued = write(client, "/api/v1/project-sources", payload)
        assert queued.status_code == 202
        job = repo.claim("github", owner)
        perform(provider, repo, job, owner, Event())
        assert repo.source_job(job["id"])["status"] == "failed"
        assert write(client, "/api/v1/project-sources", payload).status_code == 409
        # Browsing can continue beneath a verified physical root when setup used a symlink.
        with Session(app.state.engine) as session, session.begin():
            previous = session.get(ConnectionJob, evidence["ssh_job_id"])
            previous.finished_at = db_time(session)
            previous.result = {"details": {"root": "/physical/workspaces"}}
        physical = write(
            client,
            "/api/v1/project-sources",
            {"action": "directories", "path": "/physical/workspaces/child"},
        )
        assert physical.status_code == 202, physical.text
        physical_job = repo.claim("ssh", owner)
        repo.finish(physical_job["id"], owner, {"status": "error", "message": "Synthetic done"})
        # A connection-generation change fences the result of an in-flight folder browse.
        queued = write(client, "/api/v1/project-sources", {"action": "directories"})
        assert queued.status_code == 202
        job = repo.claim("ssh", owner)
        with Session(app.state.engine) as session, session.begin():
            session.get(Connection, "ssh").version += 1
        assert not repo.finish(job["id"], owner, {"status": "connected", "details": {}})
        assert not repo.renew(job["id"], owner)
        assert (
            write(client, "/api/v1/projects", {**data, "name": "Changed host"}).status_code == 422
        )
    with TestClient(create_app(settings)) as restarted:
        assert (
            restarted.get(f"/api/v1/projects/{project['id']}").json()["source"] == project["source"]
        )
    with Session(app.state.engine) as session, session.begin():
        # Preserve unrelated workspace test count assertions.
        session.delete(session.get(Project, project["id"]))
        for model in (ConnectionJob, Connection, ConnectionService):
            session.execute(delete(model))
