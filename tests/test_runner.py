"""Consumer recovery diagnostics must not disclose exception messages or data."""

from concurrent.futures import Future

from devloop.execution.docker import RunnerError, Sandbox
from devloop.runner import failed_task


def test_failed_task_logs_locations_without_exception_payload(caplog):
    pending, complete, failed = Future(), Future(), Future()
    complete.set_result(None)
    assert not failed_task([(pending, "pending"), (complete, "complete")])
    secret = "synthetic-private-database-payload"
    try:
        try:
            raise ValueError(secret)
        except ValueError as cause:
            raise RuntimeError(secret) from cause
    except RuntimeError as error:
        failed.set_exception(error)
    assert failed_task([(complete, "complete"), (failed, "failed")])
    assert "RuntimeError" in caplog.text and "ValueError" in caplog.text
    assert "test_runner.py" in caplog.text
    assert secret not in caplog.text


def test_cleanup_still_rejects_unknown_failure_and_foreign_owner(monkeypatch):
    import json
    from subprocess import CompletedProcess
    from uuid import uuid4

    import pytest

    sandbox = Sandbox.__new__(Sandbox)
    sandbox.pool, sandbox.sessions = "synthetic", set()
    identity = str(uuid4())
    for result in (
        CompletedProcess([], 1, "", "permission denied"),
        CompletedProcess([], 1, "", "Cannot connect to the Docker daemon"),
        CompletedProcess(
            [], 0, json.dumps([{"Config": {"Labels": {"devloop.pool": "other"}}}]), ""
        ),
    ):
        monkeypatch.setattr("devloop.execution.docker.command", lambda *_, value=result: value)
        with pytest.raises(RunnerError):
            sandbox.remove(identity)
