"""Consumer recovery diagnostics must not disclose exception messages or data."""

from concurrent.futures import Future

from devloop.runner import failed_task


def test_failed_task_logs_locations_without_exception_payload(caplog):
    pending, complete, failed = Future(), Future(), Future()
    complete.set_result(None)
    assert not failed_task([(pending, "pending"), (complete, "complete")])
    secret = "synthetic-private-database-payload"
    try:
        raise RuntimeError(secret)
    except RuntimeError as error:
        failed.set_exception(error)
    assert failed_task([(complete, "complete"), (failed, "failed")])
    assert "RuntimeError" in caplog.text and "test_runner.py" in caplog.text
    assert secret not in caplog.text
