import re
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from devloop.settings import Settings
from devloop.web.app import create_app

PROXY = "test-proxy-" + "p" * 40
CSRF = "test-csrf-" + "c" * 40
API = "test-api-" + "a" * 40


def hosted_app(tmp_path):
    app = create_app(
        Settings(
            _env_file=None,
            environment="development",
            public_base_url="https://testserver",
            docs_dir=tmp_path,
            operator_proxy_secret=PROXY,
            csrf_secret=CSRF,
            operator_api_token=API,
        )
    )
    app.state.workspace = SimpleNamespace(
        projects=lambda: [],
        create_project=lambda *_: pytest.fail("Invalid input must not reach persistence"),
    )
    from devloop.workflow.connections_contracts import ConnectionsView, ConnectionView

    app.state.connections = SimpleNamespace(
        snapshot=lambda: ConnectionsView(
            service_available=False,
            connections=[
                ConnectionView(kind=k, status="disconnected") for k in ("github", "codex", "ssh")
            ],
        )
    )
    return app


def proxy_headers():
    return {"X-DevLoop-Proxy": PROXY, "X-DevLoop-Operator": "test-operator"}


def test_hosted_web_fails_closed_without_access_configuration(tmp_path):
    with pytest.raises(ValueError, match="requires"):
        create_app(Settings(_env_file=None, environment="development", docs_dir=tmp_path))


def test_proxy_assertion_is_required_and_api_key_is_separate(tmp_path):
    with TestClient(hosted_app(tmp_path), base_url="https://testserver") as client:
        for headers in (
            {},
            {"X-DevLoop-Operator": "forged"},
            {"X-DevLoop-Proxy": "forged", "X-DevLoop-Operator": "test"},
            {"X-DevLoop-Api-Key": PROXY},
        ):
            assert client.get("/api/v1/projects", headers=headers).status_code == 401
        assert client.get("/api/v1/projects", headers=proxy_headers()).status_code == 200
        assert client.get("/api/v1/projects", headers={"X-DevLoop-Api-Key": API}).status_code == 200
        assert client.get(f"/api/v1/project-sources/{uuid4()}").status_code == 401
        assert (
            client.post(
                "/api/v1/project-sources",
                json={"action": "create_repository", "name": "blocked"},
                headers={"Idempotency-Key": str(uuid4())},
            ).status_code
            == 401
        )
        # Health remains available only internally; the public Caddy gate still protects it.
        assert client.get("/health/live").status_code == 200


def test_csrf_origin_signature_cookie_and_api_exemption(tmp_path):
    with TestClient(
        hosted_app(tmp_path), base_url="https://testserver", headers=proxy_headers()
    ) as client:
        page = client.get("/projects/new")
        token = re.search(r'name="_csrf" value="([^"]+)"', page.text)[1]
        cookie = page.headers["set-cookie"]
        assert "Secure" in cookie and "HttpOnly" in cookie and "SameSite=strict" in cookie
        fields = {"_csrf": token, "_key": str(uuid4()), "name": ""}
        assert client.post("/projects/new", data=fields).status_code == 403
        assert (
            client.post(
                "/api/v1/project-sources",
                json={"action": "create_repository", "name": "blocked"},
                headers={"Idempotency-Key": str(uuid4())},
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/projects/new", data=fields, headers={"Origin": "https://evil.example"}
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/projects/new",
                data={**fields, "_csrf": "forged"},
                headers={"Origin": "https://testserver"},
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/projects/new",
                data=fields,
                headers={"Origin": "https://testserver", "Sec-Fetch-Site": "cross-site"},
            ).status_code
            == 403
        )
        # Valid security reaches input validation; no database mutation is attempted.
        assert (
            client.post(
                "/projects/new", data=fields, headers={"Origin": "https://testserver"}
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/api/v1/projects",
                json={"name": ""},
                headers={"X-DevLoop-Api-Key": API, "Idempotency-Key": str(uuid4())},
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/api/v1/projects",
                json={"name": ""},
                headers={
                    "Origin": "https://testserver",
                    "X-CSRF-Token": token,
                    "Idempotency-Key": str(uuid4()),
                },
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/projects/new", content="x" * 65537, headers={"Origin": "https://testserver"}
            ).status_code
            == 413
        )


def test_validation_errors_do_not_echo_secret_values(tmp_path):
    with TestClient(
        hosted_app(tmp_path), base_url="https://testserver", headers={"X-DevLoop-Api-Key": API}
    ) as client:
        response = client.post(
            "/api/v1/connections/github/actions",
            headers={"Idempotency-Key": str(uuid4())},
            json={"kind": "github", "config": {"credential_ref": "ghp_do-not-leak"}},
        )
        assert response.status_code == 422
        assert "ghp_do-not-leak" not in response.text


def test_next_loop_priority_keeps_operator_and_csrf_protection(tmp_path):
    path = f"/projects/{uuid4()}/next-loop-priority"
    payload = {"priority": "A race", "version": 1}
    with TestClient(hosted_app(tmp_path), base_url="https://testserver") as client:
        assert client.put("/api/v1" + path, json=payload).status_code == 401
        assert client.post(path, data=payload).status_code == 401
        assert (
            client.put("/api/v1" + path, json=payload, headers=proxy_headers()).status_code == 403
        )
        assert client.post(path, data=payload, headers=proxy_headers()).status_code == 403
        # A separate API key reaches validation without browser CSRF.
        response = client.put(
            "/api/v1" + path,
            json={"priority": "x" * 4001, "version": 1},
            headers={"X-DevLoop-Api-Key": API, "Idempotency-Key": str(uuid4())},
        )
        assert response.status_code == 422
