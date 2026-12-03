import os
import subprocess
import sys

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import make_url

from devloop.settings import Settings
from devloop.storage.database import expected_heads, make_engine
from devloop.web.app import create_app

pytestmark = pytest.mark.integration


def test_migration_readiness_restart_and_worker(tmp_path, monkeypatch):
    url = os.environ.get("DEVLOOP_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Run make integration with its disposable PostgreSQL instance")
    assert make_url(url).database == "devloop_test", "Use only the disposable integration database"
    monkeypatch.setenv("DEVLOOP_DATABASE_URL", url)
    config = Config("alembic.ini")
    settings = Settings(_env_file=None, database_url=url, docs_dir=tmp_path)
    with TestClient(create_app(settings)) as client:
        assert client.get("/health/ready").status_code == 503
        command.upgrade(config, "0006_project_sources")
        legacy_id = "00000000-0000-0000-0000-000000000016"
        engine = make_engine(settings)
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO projects (id, name, name_key, description, repository, version, "
                    "created_at, updated_at) VALUES (:id, 'Legacy template', 'legacy template', "
                    "'', '', 1, now(), now())"
                ),
                {"id": legacy_id},
            )
            connection.execute(
                text(
                    "INSERT INTO loop_settings (project_id, instruction, cadence, "
                    "interval_minutes, max_iterations, max_runtime_minutes, max_concurrency, "
                    "stop_on_failure, version) "
                    "VALUES (:id, 'Keep my instructions', 'interval', 45, 4, 30, 2, true, 3)"
                ),
                {"id": legacy_id},
            )
        command.upgrade(config, "head")
        with engine.begin() as connection:
            row = connection.execute(
                text(
                    "SELECT instruction, interval_minutes, version, template_id, template_version, "
                    "objective FROM loop_settings WHERE project_id = :id"
                ),
                {"id": legacy_id},
            ).one()
            assert tuple(row) == ("Keep my instructions", 45, 3, "custom", 1, "")
            connection.execute(text("DELETE FROM projects WHERE id = :id"), {"id": legacy_id})
        engine.dispose()
        command.upgrade(config, "head")
        assert client.get("/health/ready").status_code == 200
    # Creating a new process/app preserves the schema and requires no in-memory state.
    with TestClient(create_app(settings)) as client:
        assert client.get("/health/ready").status_code == 200
        engine = make_engine(settings)
        try:
            with engine.begin() as connection:
                connection.execute(
                    text("UPDATE alembic_version SET version_num = 'unknown_revision'")
                )
            assert client.get("/health/ready").status_code == 503
            with engine.begin() as connection:
                connection.execute(
                    text("UPDATE alembic_version SET version_num = :head"),
                    {"head": next(iter(expected_heads()))},
                )
        finally:
            engine.dispose()
        command.downgrade(config, "base")
        assert client.get("/health/ready").status_code == 503
        command.upgrade(config, "head")
        assert client.get("/health/ready").status_code == 200
    result = subprocess.run(
        [sys.executable, "-m", "devloop.worker", "--once"],
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr
    assert "Workflow scheduler ready" in result.stderr
