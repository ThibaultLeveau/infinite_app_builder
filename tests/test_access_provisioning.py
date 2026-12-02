import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "provision_access", Path("scripts/provision-operator-access.py")
)
provisioning = importlib.util.module_from_spec(spec)
spec.loader.exec_module(provisioning)


def test_provisioning_preserves_database_and_is_idempotent(tmp_path, capsys):
    env = tmp_path / "production.env"
    original = "DEVLOOP_DATABASE_URL=fixture-only\n"
    env.write_text(original)
    env.chmod(0o600)
    provisioning.provision(env, tmp_path)
    updated = env.read_text()
    assert updated.startswith(original)
    values = [line.split("=", 1)[1] for line in updated.splitlines()[1:]]
    assert len(set(values)) == 3
    assert all(len(value) == 64 for value in values)
    private = tmp_path / "devloop-operator.caddy"
    assert private.stat().st_mode & 0o777 == 0o600
    assert env.stat().st_mode & 0o777 == 0o600
    provisioning.provision(env, tmp_path)
    assert env.read_text() == updated
    output = capsys.readouterr().out
    assert all(value not in output for value in values)
    private.write_text("different assertion")
    with pytest.raises(ValueError, match="rotation"):
        provisioning.provision(env, tmp_path)
    assert env.read_text() == updated
