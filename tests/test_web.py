from types import SimpleNamespace

from fastapi.testclient import TestClient

from devloop.settings import Settings
from devloop.web.app import create_app


def test_workspace_shell_and_liveness(tmp_path):
    app = create_app(Settings(_env_file=None, docs_dir=tmp_path, revision="test-revision"))
    app.state.workspace = SimpleNamespace(projects=lambda: [])
    with TestClient(app) as client:
        home = client.get("/")
        assert home.status_code == 200
        assert "What will you build next?" in home.text
        assert "Fixture workflows available" in home.text
        assert "/projects/new" in home.text
        assert "/documentation/next-steps/" in home.text
        assert client.get("/health/live").json() == {"status": "ok", "revision": "test-revision"}
        status = client.get("/api/v1/status").json()
        assert status["phase"] == "workflows"
        assert status["mode"] == "demo"
        assert status["scheduling_enabled"] is True
        assert status["execution_scope"] == "fixture_and_static_targets"
        assert status["live_execution_enabled"] is True
        assert client.get("/static/app.css").status_code == 200
        assert client.get("/static/app.js").status_code == 200
        assert "noindex" in home.headers["X-Robots-Tag"]
        assert home.headers["Cache-Control"] == "no-store"


def test_unavailable_database_is_not_ready_and_does_not_leak_secrets(tmp_path):
    app = create_app(
        Settings(
            _env_file=None,
            docs_dir=tmp_path,
            database_url="postgresql+psycopg://user:do-not-leak@127.0.0.1:1/devloop",
        )
    )
    with TestClient(app) as client:
        for path in ("/health/ready", "/api/v1/projects", "/"):
            response = client.get(path)
            assert response.status_code == 503
            assert "do-not-leak" not in response.text
            assert "postgresql" not in response.text
        assert client.get("/health/live").status_code == 200


def test_host_validation_and_openapi(tmp_path):
    with TestClient(create_app(Settings(_env_file=None, docs_dir=tmp_path))) as client:
        assert client.get("/", headers={"host": "untrusted.example"}).status_code == 400
        schema = client.get("/api/openapi.json").json()
        assert "/api/v1/status" in schema["paths"]
        assert "503" in schema["paths"]["/health/ready"]["get"]["responses"]
        assert "post" in schema["paths"]["/api/v1/projects"]
        assert (
            schema["components"]["securitySchemes"]["APIKeyHeader"]["name"] == "X-DevLoop-Api-Key"
        )
        for path, methods in schema["paths"].items():
            for method, operation in methods.items():
                if method in ("post", "put", "patch"):
                    assert any(
                        p["name"] == "Idempotency-Key" and p["required"]
                        for p in operation["parameters"]
                    ), path
