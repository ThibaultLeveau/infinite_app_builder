import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from devloop.integrations.secrets import PrivateStore
from devloop.settings import Settings
from devloop.storage.connections import ConnectionRepository
from devloop.storage.connections_models import Connection, ConnectionJob, ConnectionService
from devloop.storage.database import db_time
from devloop.storage.models import Mutation
from devloop.web.app import create_app

pytestmark = pytest.mark.integration
TOKEN = "synthetic-connection-api-token-" + "x" * 32


def test_connection_queue_retries_fencing_secrets_and_restart(tmp_path, monkeypatch):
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
        operator_api_token=TOKEN,
        public_base_url="http://testserver",
    )
    app = create_app(settings)
    repo = ConnectionRepository(app.state.engine)
    store = PrivateStore(tmp_path / "credentials")
    owner = str(uuid4())
    with Session(app.state.engine) as session, session.begin():
        for model in (ConnectionJob, Connection, ConnectionService):
            session.execute(delete(model))

    def write(client, kind, payload, key=None):
        return client.post(
            f"/api/v1/connections/{kind}/actions",
            json=payload,
            headers={
                "X-DevLoop-Api-Key": TOKEN,
                "Idempotency-Key": key or str(uuid4()),
            },
        )

    with TestClient(app) as client:
        assert not client.get("/api/v1/connections").json()["service_available"]
        assert write(client, "github", {"action": "start", "version": 0}).status_code == 503
        repo.heartbeat(store.public_key(), "synthetic")
        key = str(uuid4())
        payload = {"action": "start", "version": 0}
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: write(client, "github", payload, key), range(4)))
        assert all(r.status_code == 202 for r in results)
        assert len({r.json()["job_id"] for r in results}) == 1
        assert write(client, "github", {**payload, "owner": "changed"}, key).status_code == 409
        assert write(client, "github", payload).status_code == 409
        job = repo.claim("github", owner)
        assert not repo.renew(job["id"], str(uuid4()))
        assert repo.finish(
            job["id"],
            owner,
            {
                "status": "needs_action",
                "challenge": {
                    "type": "github_manifest",
                    "url": "https://github.com/settings/apps/new?state=synthetic-state",
                    "manifest": "{}",
                },
            },
        )
        current = client.get("/api/v1/connections").json()["connections"][0]
        assert "synthetic-state" not in json.dumps(current)
        assert (
            client.get("/api/v1/connections/github/challenge").json()["data"]["type"]
            == "github_manifest"
        )
        callback_key = str(uuid4())
        callback = {
            "action": "complete",
            "version": current["version"],
            "code": "synthetic-secret-code",
            "state": "synthetic-state",
        }
        receipt = write(client, "github", callback, callback_key)
        assert receipt.status_code == 202, receipt.text
        with Session(app.state.engine) as session:
            queued = session.get(ConnectionJob, receipt.json()["job_id"])
            assert "synthetic-secret-code" not in queued.sealed_input
            assert "synthetic-secret-code" not in json.dumps(queued.inputs)
            assert store.unseal(queued.sealed_input)["code"] == "synthetic-secret-code"
            assert "synthetic-secret-code" not in json.dumps(
                session.get(Mutation, callback_key).result
            )
        running = repo.claim("github", owner)
        version = client.get("/api/v1/connections").json()["connections"][0]["version"]
        assert write(client, "github", {"action": "cancel", "version": version}).status_code == 202
        assert not repo.finish(running["id"], owner, {"status": "connected"})
        assert not repo.publish_challenge(running["id"], owner, {"type": "wrong"}, 900)
        cancelled = repo.claim("github", owner)
        assert repo.finish(cancelled["id"], owner, {"status": "disconnected"})
        with Session(app.state.engine) as session:
            assert session.get(ConnectionJob, running["id"]).sealed_input is None
        ssh = write(
            client,
            "ssh",
            {
                "action": "start",
                "version": 0,
                "ssh": {
                    "host": "server.example.invalid",
                    "username": "synthetic",
                    "base_path": "/srv/synthetic",
                },
            },
        )
        assert ssh.status_code == 202
        abandoned = repo.claim("ssh", owner)
        with Session(app.state.engine) as session, session.begin():
            session.get(ConnectionJob, abandoned["id"]).lease_until = db_time(session) - timedelta(
                seconds=1
            )
        repo.heartbeat(store.public_key(), "synthetic")
        assert not repo.finish(abandoned["id"], owner, {"status": "connected"})
        for path in (
            "/settings",
            "/settings/connect/github",
            "/settings/connect/codex",
            "/settings/connect/ssh",
        ):
            response = client.get(path)
            assert response.status_code == 200, response.text
            assert "Credential reference" not in response.text
        assert write(client, "codex", {"action": "start", "version": 0}).status_code == 202
        waiting = repo.claim("codex", owner)
        repo.publish_challenge(
            waiting["id"], owner, {"type": "codex_device", "user_code": "TEST-1234"}, 60
        )
        assert "TEST-1234" not in client.get("/api/v1/connections").text
        with Session(app.state.engine) as session, session.begin():
            session.get(Connection, "codex").challenge_expires_at = db_time(session) - timedelta(
                seconds=1
            )
        assert client.get("/api/v1/connections/codex/challenge").json()["data"] == {}
    with TestClient(create_app(settings)) as restarted:
        result = restarted.get("/api/v1/connections").json()
        ssh = next(c for c in result["connections"] if c["kind"] == "ssh")
        assert ssh["status"] == "error"
        assert ssh["config"]["host"] == "server.example.invalid"
        assert write(restarted, "github", callback, callback_key).json() == receipt.json()
    replacement = PrivateStore(tmp_path / "replacement").public_key()
    with pytest.raises(RuntimeError, match="Another credential store"):
        repo.heartbeat(replacement, "replacement")
    with Session(app.state.engine) as session, session.begin():
        for identity in (1, 2):
            session.get(ConnectionService, identity).seen_at = db_time(session) - timedelta(
                seconds=30
            )
    repo.heartbeat(replacement, "replacement")
    assert all(c["status"] == "error" for c in repo.snapshot()["connections"])
    assert not repo.finish(waiting["id"], owner, {"status": "connected"})
    assert repo.challenge("codex")["data"] == {}
    # Keep unrelated workspace/workflow tests independent of these synthetic records.
    with Session(app.state.engine) as session, session.begin():
        for model in (ConnectionJob, Connection, ConnectionService):
            session.execute(delete(model))
        assert not list(session.scalars(select(ConnectionJob)))
