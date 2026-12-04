"""The approved reset is one migration; connection rows survive byte for byte."""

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


def test_reset_preserves_connections_and_restart_readiness(tmp_path, monkeypatch):
    url = os.environ.get("DEVLOOP_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Run make integration with disposable PostgreSQL")
    assert make_url(url).database == "devloop_test"
    monkeypatch.setenv("DEVLOOP_DATABASE_URL", url)
    config = Config("alembic.ini")
    settings = Settings(_env_file=None, database_url=url, docs_dir=tmp_path)
    engine = make_engine(settings)
    # This test exclusively owns the disposable database, never a production URL.
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    with TestClient(create_app(settings)) as client:
        assert client.get("/health/ready").status_code == 503
        command.upgrade(config, "0010_optional_cycle_limits")
        with engine.begin() as conn:
            conn.execute(
                text("""
                INSERT INTO projects
                (id, name, name_key, description, repository, version, created_at, updated_at)
                VALUES ('00000000-0000-0000-0000-000000000016', 'Old project', 'old project',
                '', '', 1, now(), now())
            """)
            )
            # Use explicit synthetic connection metadata, no provider credentials.
            conn.execute(
                text("""
                INSERT INTO connections (kind, status, config, details, message,
                version, challenge) VALUES ('codex', 'connected', '{"model":"synthetic"}',
                '{"account":"synthetic"}', 'Verified synthetic account', 6, '{}')
            """)
            )
            before = conn.execute(text("SELECT row_to_json(c)::text FROM connections c")).all()
        command.upgrade(config, "head")
        command.upgrade(config, "head")
        with engine.begin() as conn:
            assert (
                conn.execute(text("SELECT row_to_json(c)::text FROM connections c")).all() == before
            )
            assert conn.scalar(text("SELECT count(*) FROM projects")) == 0
            assert conn.scalar(text("SELECT to_regclass('development_cycles')")) is None
            assert conn.scalar(text("SELECT to_regclass('loop_tool_calls')")) is not None
            conn.execute(text("DELETE FROM connections"))
        assert client.get("/health/ready").status_code == 200
    with TestClient(create_app(settings)) as restarted:
        assert restarted.get("/health/ready").status_code == 200
        with engine.begin() as conn:
            conn.execute(text("UPDATE alembic_version SET version_num='unknown_revision'"))
        assert restarted.get("/health/ready").status_code == 503
        with engine.begin() as conn:
            conn.execute(
                text("UPDATE alembic_version SET version_num=:head"),
                {"head": next(iter(expected_heads()))},
            )
        assert restarted.get("/health/ready").status_code == 200
    result = subprocess.run(
        [sys.executable, "-m", "devloop.worker", "--once"],
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr
    with engine.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM service_heartbeats WHERE kind='worker'")) == 1
    engine.dispose()
