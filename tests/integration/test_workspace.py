import os
import re
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from source_fixture import seed
from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from devloop.settings import Settings
from devloop.storage.models import Chat, Message, Mutation
from devloop.web.app import create_app

pytestmark = pytest.mark.integration
API_TOKEN = "disposable-integration-api-token-" + "x" * 32


def test_workspace_transactions_retry_restart_and_html(tmp_path, monkeypatch):
    url = os.environ.get("DEVLOOP_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Run make integration with its disposable PostgreSQL instance")
    assert make_url(url).database == "devloop_test"
    monkeypatch.setenv("DEVLOOP_DATABASE_URL", url)
    command.upgrade(Config("alembic.ini"), "head")
    settings = Settings(
        _env_file=None,
        environment="test",
        database_url=url,
        docs_dir=tmp_path,
        public_base_url="http://testserver",
        operator_api_token=API_TOKEN,
    )
    app = create_app(settings)
    sources = seed(app.state.engine)

    def write(client, method, path, body, key=None):
        if path == "/api/v1/projects":
            body = {**body, **sources}
        return getattr(client, method)(
            path,
            json=body,
            headers={"X-DevLoop-Api-Key": API_TOKEN, "Idempotency-Key": key or str(uuid4())},
        )

    with TestClient(app) as client:
        key = str(uuid4())
        response = write(
            client,
            "post",
            "/api/v1/projects",
            {"name": "Workspace test", "repository": "synthetic/target"},
            key,
        )
        assert response.status_code == 201, response.text
        project = response.json()
        project_id = project["id"]
        replay = write(
            client,
            "post",
            "/api/v1/projects",
            {"name": "Workspace test", "repository": "synthetic/target"},
            key,
        )
        assert replay.json() == project
        assert (
            write(client, "post", "/api/v1/projects", {"name": "Different"}, key).status_code == 409
        )
        assert (
            write(client, "post", "/api/v1/projects", {"name": "WORKSPACE TEST"}).status_code == 409
        )
        other = write(client, "post", "/api/v1/projects", {"name": "Other project"}).json()
        base = f"/api/v1/projects/{project_id}"
        folder = write(client, "post", base + "/folders", {"name": "Ideas"}).json()
        assert write(client, "post", base + "/folders", {"name": "ideas"}).status_code == 409
        chat = write(
            client,
            "post",
            base + "/chats",
            {"message": "Keep this idea after restart", "folder_id": folder["id"]},
        ).json()
        assert chat["execution_status"] == "unavailable"
        messages_url = f"/api/v1/chats/{chat['id']}/messages"
        assert len(client.get(messages_url).json()) == 1
        foreign_key = str(uuid4())
        invalid = write(
            client,
            "post",
            f"/api/v1/projects/{other['id']}/chats",
            {"message": "Wrong folder", "folder_id": folder["id"]},
            foreign_key,
        )
        assert invalid.status_code == 422
        assert (
            client.get(f"/api/v1/projects/{other['id']}/chats?folder_id={folder['id']}").status_code
            == 422
        )
        with Session(app.state.engine) as session:
            assert session.get(Mutation, foreign_key) is None
            assert (
                len(session.scalars(select(Chat).where(Chat.project_id == project_id)).all()) == 1
            )
        with Session(app.state.engine) as session, pytest.raises(IntegrityError):
            session.add(
                Chat(project_id=other["id"], folder_id=folder["id"], title="Bypass attempt")
            )
            session.commit()
        # Simultaneous retries must commit exactly one message and one receipt.
        message_key = str(uuid4())

        def concurrent_message(_):
            return write(
                client, "post", messages_url, {"body": "One message despite retries"}, message_key
            )

        with ThreadPoolExecutor(max_workers=4) as pool:
            replies = list(pool.map(concurrent_message, range(4)))
        assert all(r.status_code == 201 for r in replies)
        assert len({r.json()["id"] for r in replies}) == 1
        assert len(client.get(messages_url).json()) == 2
        updated = write(
            client,
            "patch",
            base,
            {"name": "Renamed project", "repository": "synthetic/target", "version": 1},
        )
        assert updated.status_code == 200
        assert (
            write(client, "patch", base, {"name": "Stale overwrite", "version": 1}).status_code
            == 409
        )
        loop = write(
            client,
            "put",
            base + "/loop",
            {
                "instruction": "Improve the fixture",
                "cadence": "interval",
                "interval_minutes": 15,
                "max_iterations": 3,
            },
        )
        assert loop.status_code == 200, loop.text
        assert loop.json()["execution_enabled"] is False
        assert write(client, "put", base + "/loop", {"version": 0}).status_code == 409
        for kind, config in {
            "github": {"owner": "fixture", "credential_ref": "GITHUB_TEST_REF"},
            "codex": {"model": "test-model", "reasoning_effort": "high"},
            "ssh": {"host": "example.invalid", "username": "test", "base_path": "/srv/fixtures"},
        }.items():
            profile = write(
                client, "put", f"/api/v1/integrations/{kind}", {"kind": kind, "config": config}
            )
            assert profile.status_code == 200, profile.text
            assert profile.json()["connection_status"] == "not_connected"
        assert (
            write(
                client, "put", "/api/v1/integrations/github", {"kind": "codex", "config": {}}
            ).status_code
            == 422
        )
        # Real HTML forms use the same service and render escaped content after redirects.
        new_chat_url = f"/projects/{project_id}/chats/new"
        page = client.get(new_chat_url)
        assert page.status_code == 200
        fields = {
            name: re.search(rf'name="{name}" value="([^"]+)"', page.text)[1]
            for name in ("_csrf", "_key")
        }
        html_chat = client.post(
            new_chat_url,
            data={**fields, "message": "<script>alert('fixture')</script>", "folder_id": ""},
            headers={"Origin": "http://testserver"},
        )
        assert html_chat.status_code == 200, html_chat.text
        assert "&lt;script&gt;" in html_chat.text
        assert "<script>alert('fixture')</script>" not in html_chat.text
        for path in (
            "/",
            "/settings",
            f"/projects/{project_id}",
            f"/projects/{project_id}/conversations",
            f"/projects/{project_id}/conversations?folder={folder['id']}",
            f"/projects/{project_id}?folder={folder['id']}",
            f"/projects/{project_id}/settings",
            f"/projects/{project_id}/loop",
            f"/chats/{chat['id']}/settings",
        ):
            assert client.get(path).status_code == 200, path
        assert (
            client.get("/api/v1/status").json()["execution_scope"] == "fixture_and_static_targets"
        )
    with TestClient(create_app(settings)) as restarted:
        assert restarted.get(base).json()["name"] == "Renamed project"
        assert len(restarted.get(messages_url).json()) == 2
        assert restarted.get(base + "/loop").json()["max_iterations"] == 3
        assert all(p["version"] == 1 for p in restarted.get("/api/v1/integrations").json())
        assert (
            write(
                restarted,
                "post",
                messages_url,
                {"body": "One message despite retries"},
                message_key,
            ).json()["id"]
            == replies[0].json()["id"]
        )
    with Session(app.state.engine) as session:
        assert (
            len(
                session.scalars(
                    select(Message).join(Chat).where(Chat.project_id == project_id)
                ).all()
            )
            == 3
        )
