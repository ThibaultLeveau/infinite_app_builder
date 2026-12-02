import pytest
from pydantic import ValidationError

from devloop.settings import Settings


def test_live_mode_is_rejected():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, mode="live")


def test_postgresql_required_and_credentials_masked():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, database_url="sqlite:///demo.db")
    settings = Settings(_env_file=None, database_url="postgresql+psycopg://user:private@db/devloop")
    assert "private" not in repr(settings)


@pytest.mark.parametrize("seconds", [0, -1, 3601])
def test_heartbeat_interval_is_bounded(seconds):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, worker_poll_seconds=seconds)


def test_invalid_access_secrets_are_hidden_in_startup_errors():
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None, operator_proxy_secret="short-private-value")
    assert "short-private-value" not in str(error.value)
