import os
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from github_fixture import BASE, SyntheticGitHub
from sqlalchemy import delete, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from devloop.integrations.publishing import GitHubPublishing
from devloop.integrations.secrets import PrivateStore
from devloop.publisher import publish
from devloop.settings import Settings
from devloop.storage.connections import ConnectionRepository
from devloop.storage.connections_models import Connection, ConnectionJob, ConnectionService
from devloop.storage.publishing import PublicationRepository
from devloop.storage.publishing_models import GitHubPublication
from devloop.storage.runs import db_time
from devloop.web.app import create_app

pytestmark = pytest.mark.integration
TOKEN = "synthetic-publishing-token-" + "x" * 32


def test_review_publish_recovery_and_credential_separation(tmp_path, monkeypatch):
    url = os.environ.get("DEVLOOP_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Run make integration")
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
    engine = app.state.engine
    connections, publications = ConnectionRepository(engine), PublicationRepository(engine)
    publisher_store, connector_store = (
        PrivateStore(tmp_path / "publisher"),
        PrivateStore(tmp_path / "connector"),
    )
    api = SyntheticGitHub()
    publisher_store.save("github.json", api.app)
    writer = GitHubPublishing(publisher_store, api.request)
    owner = str(uuid4())
    with Session(engine) as session, session.begin():
        for model in (GitHubPublication, ConnectionJob, Connection, ConnectionService):
            session.execute(delete(model))
    connections.heartbeat(connector_store.public_key(), "synthetic", kinds=("codex", "ssh"))
    assert not connections.snapshot()["connections"][0]["service_available"]
    connections.heartbeat(publisher_store.public_key(), "synthetic", kinds=("github",))
    assert connections.snapshot()["service_available"]
    with Session(engine) as session, session.begin():
        session.add(
            Connection(
                kind="github",
                version=3,
                status="connected",
                verified_at=db_time(session),
                details={
                    "write_access": True,
                    "repository": "synthetic/target",
                    "repository_id": 321,
                    "installation_id": 789,
                    "base_sha": BASE,
                    "default_branch": "main",
                },
            )
        )

    def write(client, path, body, key=None):
        return client.post(
            path,
            json=body,
            headers={"X-DevLoop-Api-Key": TOKEN, "Idempotency-Key": key or str(uuid4())},
        )

    with TestClient(app) as client:
        endpoint = "/api/v1/github/publications"
        data = {
            "kind": "issue",
            "connection_version": 3,
            "repository": "synthetic/target",
            "title": "Synthetic issue",
            "body": "Review before send",
        }
        key = str(uuid4())
        with ThreadPoolExecutor(max_workers=4) as pool:
            responses = list(pool.map(lambda _: write(client, endpoint, data, key), range(4)))
        assert all(r.status_code == 201 for r in responses)
        assert len({r.json()["id"] for r in responses}) == 1
        value = responses[0].json()
        assert value["status"] == "draft" and publications.claim(owner) is None
        assert write(client, endpoint, {**data, "repository": "someone/other"}).status_code == 409
        assert write(client, endpoint, {**data, "title": "Different"}, key).status_code == 409
        identity = value["id"]
        actions = endpoint + "/" + identity + "/actions"
        action_key = str(uuid4())
        queued = write(client, actions, {"action": "publish", "version": 1}, action_key)
        assert queued.status_code == 202
        assert (
            write(client, actions, {"action": "publish", "version": 1}, action_key).json()
            == queued.json()
        )
        assert write(client, actions, {"action": "publish", "version": 1}).status_code == 409
        claim = publications.claim(owner)
        assert not publications.progress(identity, str(uuid4()), {"unexpected": True})
        api.fail_after = "/issues"
        publish(writer, publications, claim, owner, Event())
        failed = client.get(endpoint + "/" + identity).json()
        assert (
            failed["status"] == "attention" and "checkpoint" not in failed and "owner" not in failed
        )
        assert len(api.issues) == 1
        assert (
            write(
                client, actions, {"action": "reconcile", "version": failed["version"]}
            ).status_code
            == 202
        )
        publish(writer, publications, publications.claim(owner), owner, Event())
        complete = client.get(endpoint + "/" + identity).json()
        assert complete["status"] == "completed" and len(api.issues) == 1
        assert (
            "https://github.com/synthetic/target/issues/1" in client.get("/github/" + identity).text
        )

        # A new app instance observes committed results and replays the original receipt.
        with TestClient(create_app(settings)) as restarted:
            assert restarted.get(endpoint + "/" + identity).json() == complete
            assert write(restarted, endpoint, data, key).json() == value

        prepared = write(
            client,
            endpoint,
            {
                **data,
                "kind": "pull_request",
                "files": [{"path": "docs/example.md", "content": "  exact\n"}],
            },
        ).json()
        assert (
            write(
                client,
                endpoint + "/" + prepared["id"] + "/actions",
                {"action": "publish", "version": 1},
            ).status_code
            == 202
        )
        abandoned = publications.claim(owner)
        assert publications.progress(
            abandoned["id"], owner, {**abandoned["checkpoint"], "branch": "saved-recovery-evidence"}
        )
        with Session(engine) as session, session.begin():
            session.get(GitHubPublication, abandoned["id"]).lease_until = db_time(
                session
            ) - timedelta(seconds=1)
        assert publications.claim(str(uuid4())) is None
        assert publications.get(abandoned["id"])["status"] == "attention"
        assert not publications.finish(abandoned["id"], owner, result={"url": "wrong"})
        assert (
            publications.get(abandoned["id"])["checkpoint"]["branch"] == "saved-recovery-evidence"
        )

        # A disconnect fences a queued write before any provider I/O.
        pending = write(client, endpoint, {**data, "title": "Fenced request"}).json()
        assert (
            write(
                client,
                endpoint + "/" + pending["id"] + "/actions",
                {"action": "publish", "version": 1},
            ).status_code
            == 202
        )
        response = write(
            client, "/api/v1/connections/github/actions", {"action": "disconnect", "version": 3}
        )
        assert response.status_code == 202
        assert publications.claim(owner) is None
        assert publications.get(pending["id"])["status"] == "attention"
        assert len(api.issues) == 1
        # Only publisher's mailbox can decrypt GitHub callback inputs.
        connections.finish(
            connections.claim("github", owner)["id"],
            owner,
            {"status": "needs_action", "challenge": {"type": "github_manifest"}},
        )
        version = connections.snapshot()["connections"][0]["version"]
        receipt = write(
            client,
            "/api/v1/connections/github/actions",
            {
                "action": "complete",
                "version": version,
                "code": "synthetic-code",
                "state": "synthetic-state",
            },
        ).json()
        with Session(engine) as session:
            sealed = session.get(ConnectionJob, receipt["job_id"]).sealed_input
            assert publisher_store.unseal(sealed)["code"] == "synthetic-code"
            with pytest.raises(ValueError):
                connector_store.unseal(sealed)
        assert client.get("/github").status_code == 200
    # Retain publication entities for the disposable backup/restore test; clear setup only.
    with Session(engine) as session, session.begin():
        for model in (ConnectionJob, Connection, ConnectionService):
            session.execute(delete(model))
        assert len(list(session.scalars(select(GitHubPublication)))) == 3
