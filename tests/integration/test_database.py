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
        command.upgrade(config, "head")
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
    assert "scheduling is not implemented" in result.stderr
