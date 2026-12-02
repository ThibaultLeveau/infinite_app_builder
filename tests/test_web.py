from fastapi.testclient import TestClient

from devloop.settings import Settings
from devloop.web.app import create_app


def test_read_only_foundation_and_liveness(tmp_path):
    app = create_app(Settings(_env_file=None, docs_dir=tmp_path, revision="test-revision"))
    with TestClient(app) as client:
        home = client.get("/")
        assert home.status_code == 200
        assert "Your next build" in home.text
        assert "No agents are running" in home.text
        assert "/documentation/next-steps/" in home.text
        assert client.get("/health/live").json() == {"status": "ok", "revision": "test-revision"}
        status = client.get("/api/v1/status").json()
        assert status["phase"] == "foundation"
        assert status["mode"] == "demo"
        assert status["scheduling_enabled"] is False
        assert client.post("/api/v1/objectives", json={"title": "Do work"}).status_code == 404
        assert client.post("/").status_code == 405
        assert client.get("/static/app.css").status_code == 200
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
        response = client.get("/health/ready")
        assert response.status_code == 503
        assert response.json()["status"] == "unavailable"
        assert "do-not-leak" not in response.text
        assert "postgresql" not in response.text
        assert client.get("/health/live").status_code == 200


def test_host_validation_and_openapi(tmp_path):
    with TestClient(create_app(Settings(_env_file=None, docs_dir=tmp_path))) as client:
        assert client.get("/", headers={"host": "untrusted.example"}).status_code == 400
        schema = client.get("/api/openapi.json").json()
        assert "/api/v1/status" in schema["paths"]
        assert "503" in schema["paths"]["/health/ready"]["get"]["responses"]
        assert all(set(path) <= {"get"} for path in schema["paths"].values())
