import base64
import hashlib
import json
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519, rsa
from fastapi.testclient import TestClient

from devloop.integrations.codex import Codex
from devloop.integrations.common import ConnectionFailure, command
from devloop.integrations.github import CREATION_PERMISSION, PERMISSIONS, GitHub
from devloop.integrations.secrets import PrivateStore, seal
from devloop.integrations.ssh import SSH, host_key, public_address
from devloop.settings import Settings
from devloop.storage.workspace import WorkspaceError
from devloop.web.app import create_app
from devloop.workflow.connections import Connections
from devloop.workflow.connections_contracts import ConnectionInput


class Progress:
    def __init__(self):
        self.challenges = []

    def check(self):
        pass

    def challenge(self, value, seconds):
        self.challenges.append((value, seconds))


def job(action, **inputs):
    return {"action": action, "inputs": inputs, "config": {}}


def test_private_mailbox_and_file_permissions(tmp_path):
    store = PrivateStore(tmp_path / "private")
    encrypted = seal(store.public_key(), {"code": "synthetic-private-code"})
    assert "synthetic-private-code" not in encrypted
    assert store.unseal(encrypted) == {"code": "synthetic-private-code"}
    assert store.root.stat().st_mode & 0o777 == 0o700
    assert store.path("mailbox.pem").stat().st_mode & 0o777 == 0o600
    store.path("linked").symlink_to(tmp_path / "other")
    (tmp_path / "other").write_text("not a credential")
    with pytest.raises(OSError):
        store.read("linked")
    with pytest.raises(ValueError):
        store.path("../escape")


def test_mailbox_reuses_validation_but_checks_permissions_and_key_changes(tmp_path, monkeypatch):
    store = PrivateStore(tmp_path / "private")
    keys = [
        rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        for _ in range(2)
    ]
    store.write("mailbox.pem", keys[0])
    load = serialization.load_pem_private_key
    validations = []

    def validate(data, **options):
        validations.append(data)
        return load(data, **options)

    monkeypatch.setattr(serialization, "load_pem_private_key", validate)
    public = store.public_key()
    payload = {"code": "synthetic-mailbox"}
    old_message = seal(public, payload)
    for _ in range(3):
        assert store.public_key() == public
        assert store.unseal(old_message) == payload
    assert validations == [keys[0]]

    path = store.path("mailbox.pem")
    path.chmod(0o644)
    with pytest.raises(ValueError, match="permissions"):
        store.public_key()
    path.chmod(0o600)
    store.write("mailbox.pem", b"invalid synthetic key")
    with pytest.raises(ValueError):
        store.public_key()
    assert len(validations) == 2

    store.write("mailbox.pem", keys[1])
    rotated = store.public_key()
    assert rotated != public and store.unseal(seal(rotated, payload)) == payload
    with pytest.raises(ValueError):
        store.unseal(old_message)
    assert len(validations) == 3

    store.write("replacement.pem", keys[1])
    path.unlink()
    path.symlink_to(store.path("replacement.pem"))
    with pytest.raises(OSError):
        store.public_key()


@pytest.mark.parametrize("owner", ["", "synthetic-org"])
def test_github_manifest_callback_and_read_only_repository_access(tmp_path, owner):
    store = PrivateStore(tmp_path)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    app = {
        "id": 123,
        "slug": "synthetic-app",
        "owner": {"id": 456, "login": "synthetic"},
        "permissions": PERMISSIONS,
        "public": False,
        "pem": key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ).decode(),
    }
    called = []

    def request(path, token=None, body=None, **options):
        called.append((path, body))
        if path.startswith("/app-manifests/"):
            return app
        if path == "/app":
            return app
        if path.startswith("/app/installations?"):
            return [
                {"id": 999, "account": {"id": 999}},
                {"id": 789, "account": app["owner"], "permissions": PERMISSIONS},
            ]
        if path.endswith("/access_tokens"):
            assert path == "/app/installations/789/access_tokens"
            assert body["permissions"] == {"contents": "read", "metadata": "read"}
            return {"token": "synthetic-token-never-returned"}
        if path == "/repos/synthetic/target":
            return {"id": 321, "full_name": "synthetic/target", "default_branch": "main", "size": 1}
        if path == "/repos/synthetic/target/git/ref/heads/main":
            return {"object": {"sha": "a" * 40}}
        return {
            "repositories": [
                {"id": 321, "full_name": "synthetic/target", "private": True},
                {"full_name": "ThibaultLeveau/infinite_app_builder", "private": True},
            ]
        }

    adapter = GitHub(store, "https://workspace.example.invalid", request)
    start = adapter.run(job("start", owner=owner), Progress())
    manifest = json.loads(start["challenge"]["manifest"])
    assert not manifest["public"] and manifest["default_permissions"] == {
        **PERMISSIONS,
        **CREATION_PERMISSION,
        "checks": "read",
        "statuses": "read",
    }
    assert manifest["url"] == "https://workspace.example.invalid"
    assert manifest["hook_attributes"] == {
        "url": "https://workspace.example.invalid",
        "active": False,
    }
    assert manifest["redirect_url"] == (
        "https://workspace.example.invalid/settings/connect/github/return"
    )
    assert manifest["default_events"] == []
    registration = urlsplit(start["challenge"]["url"])
    assert registration.scheme == "https" and registration.netloc == "github.com"
    assert registration.path == (
        "/organizations/synthetic-org/settings/apps/new" if owner else "/settings/apps/new"
    )
    previous_state = parse_qs(registration.query)["state"][0]
    # Restart replaces the rejected manifest and invalidates its callback state.
    start = adapter.run(job("start", owner=owner), Progress())
    state = parse_qs(urlsplit(start["challenge"]["url"]).query)["state"][0]
    assert state != previous_state
    wrong = {
        **job("complete"),
        "sealed_input": seal(store.public_key(), {"code": "test-code", "state": previous_state}),
    }
    with pytest.raises(ConnectionFailure, match="another attempt"):
        adapter.run(wrong, Progress())
    assert called == []
    complete = {
        **job("complete"),
        "sealed_input": seal(store.public_key(), {"code": "test-code", "state": state}),
    }
    assert adapter.run(complete, Progress())["challenge"]["type"] == "github_install"
    with pytest.raises(ConnectionFailure):
        adapter.run(complete, Progress())
    result = adapter.run(job("verify", repository="synthetic/target"), Progress())
    assert result["status"] == "connected"
    assert result["details"]["repositories"] == [
        {"id": 321, "name": "synthetic/target", "private": True}
    ]
    assert "synthetic-token-never-returned" not in json.dumps(result)
    assert "PRIVATE KEY" not in json.dumps(result)
    with pytest.raises(ConnectionFailure, match="no longer accessible"):
        adapter.run(job("verify", repository="someone/else"), Progress())
    adapter.run(job("disconnect"), Progress())
    assert store.read("github.json") is None


def test_ssh_pin_is_checked_before_auth_and_shell_input_is_quoted(tmp_path):
    store = PrivateStore(tmp_path)
    server = (
        ed25519.Ed25519PrivateKey.generate()
        .public_key()
        .public_bytes(serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH)
    )
    digest = hashlib.sha256(base64.b64decode(server.split()[1])).digest()
    fingerprint = "SHA256:" + base64.b64encode(digest).decode().rstrip("=")
    scanned = b"server " + server + b"\n"
    assert host_key(scanned, fingerprint).startswith("devloop-target ssh-ed25519")
    commands = []

    def execute(args, **kwargs):
        commands.append(args)
        return (0, scanned if args[0] == "ssh-keyscan" else b"DEVLOOP_SSH_READY\n")

    adapter = SSH(store, execute=execute, resolve=lambda _: "203.0.113.1")
    config = {
        "host": "server.example.invalid",
        "username": "synthetic",
        "port": 22,
        "base_path": "/srv/a; touch /tmp/should-not-exist",
        "host_fingerprint": fingerprint,
    }
    setup = adapter.run(job("start", ssh=config), Progress())
    assert "PRIVATE KEY" not in json.dumps(setup)
    assert "restrict ssh-ed25519" in setup["details"]["setup_command"]
    result = adapter.run(job("verify", ssh=config), Progress())
    assert result["status"] == "connected"
    assert "StrictHostKeyChecking=yes" in commands[-1]
    assert "IdentityAgent=none" in commands[-1]
    assert commands[-1][-1].endswith("'/srv/a; touch /tmp/should-not-exist'")
    commands.clear()
    with pytest.raises(ConnectionFailure, match="does not match"):
        adapter.run(
            job("verify", ssh={**config, "host_fingerprint": "SHA256:" + "A" * 43}), Progress()
        )
    assert [c[0] for c in commands] == ["ssh-keyscan"]


@pytest.mark.parametrize("address", ["127.0.0.1", "::1", "169.254.169.254", "10.0.0.1"])
def test_ssh_rejects_internal_destinations(address):
    with pytest.raises(ConnectionFailure, match="public server"):
        public_address(address)


def test_codex_real_stdio_protocol_and_failed_turn_is_not_verified(tmp_path, monkeypatch):
    executable = tmp_path / "synthetic-codex"
    shutil.copyfile(Path(__file__).parent / "fixtures/codex-protocol.py", executable)
    executable.chmod(0o700)
    store = PrivateStore(tmp_path / "credentials")
    adapter = Codex(store, str(executable))
    monkeypatch.setenv("DEVLOOP_DATABASE_URL", "synthetic-do-not-forward")
    with pytest.raises(ConnectionFailure, match="Sign in"):
        adapter.run(job("verify"), Progress())
    progress = Progress()
    result = adapter.run(job("start"), progress)
    assert progress.challenges[0][0]["user_code"] == "TEST-1234"
    assert result["details"]["response_verified"] is False
    assert adapter.run(job("test", model="synthetic-model"), Progress())["details"][
        "response_verified"
    ]
    (store.path("codex-home") / "fail-response").touch()
    with pytest.raises(ConnectionFailure, match="did not complete"):
        adapter.run(job("test"), Progress())
    adapter.run(job("disconnect"), Progress())
    assert not store.path("codex-home").exists()


def test_invalid_action_fields_and_platform_target_are_rejected():
    service = Connections(None)
    with pytest.raises(WorkspaceError, match="Unexpected fields"):
        service.request(
            "codex", ConnectionInput(action="start", version=0, owner="unexpected"), None
        )
    with pytest.raises(WorkspaceError, match="separate repository"):
        service.request(
            "github",
            ConnectionInput(
                action="verify", version=0, repository="ThibaultLeveau/infinite_app_builder"
            ),
            None,
        )


def test_connection_api_and_callback_require_operator_and_csrf(tmp_path):
    settings = Settings(
        _env_file=None,
        environment="development",
        docs_dir=tmp_path,
        operator_proxy_secret="p" * 40,
        csrf_secret="s" * 40,
        public_base_url="https://testserver",
    )
    app = create_app(settings)
    app.state.workspace = SimpleNamespace(projects=lambda: [])
    with TestClient(app, base_url="https://testserver") as client:
        for path in (
            "/settings",
            "/api/v1/connections",
            "/api/v1/connections/codex/challenge",
            "/settings/connect/github/return?code=synthetic-code&state=synthetic-state",
        ):
            assert client.get(path).status_code == 401
        response = client.post(
            "/api/v1/connections/codex/actions",
            json={"action": "start", "version": 0},
            headers={"X-DevLoop-Proxy": "p" * 40, "X-DevLoop-Operator": "synthetic"},
        )
        assert response.status_code == 403


def test_provider_subprocess_deadline_and_output_limits():
    with pytest.raises(ConnectionFailure, match="timed out"):
        command([sys.executable, "-c", "import time; time.sleep(10)"], timeout=0.1)
    with pytest.raises(ConnectionFailure, match="unexpected response"):
        command([sys.executable, "-c", "print('x' * 100000)"])
    assert command([sys.executable, "-c", "print('ready')"]) == (0, b"ready\n")
    stderr = [sys.executable, "-c", "import sys; print('diagnostic', file=sys.stderr)"]
    assert command(stderr) == (0, b"")
    assert command(stderr, include_stderr=True) == (0, b"diagnostic\n")
    with pytest.raises(ConnectionFailure, match="unexpected response"):
        command(
            [sys.executable, "-c", "import sys; print('x' * 100000, file=sys.stderr)"],
            include_stderr=True,
        )


def test_publishing_routes_require_operator_and_csrf(tmp_path):
    settings = Settings(
        _env_file=None,
        environment="development",
        docs_dir=tmp_path,
        operator_proxy_secret="p" * 40,
        csrf_secret="s" * 40,
        public_base_url="https://testserver",
    )
    app = create_app(settings)
    with TestClient(app, base_url="https://testserver") as client:
        for path in ("/github", "/github/new", "/api/v1/github/publications"):
            assert client.get(path).status_code == 401
        for path in ("/github/new", "/api/v1/github/publications"):
            assert (
                client.post(
                    path,
                    json={},
                    headers={"X-DevLoop-Proxy": "p" * 40, "X-DevLoop-Operator": "synthetic"},
                ).status_code
                == 403
            )


def test_resumed_ssh_setup_refreshes_old_instructions_without_rotating_key(tmp_path):
    public = SSH(PrivateStore(tmp_path)).public_key()
    saved = {
        "service_available": True,
        "connections": [
            {
                "kind": "ssh",
                "version": 6,
                "status": "error",
                "details": {"public_key": public, "setup_command": "old unsafe append"},
            }
        ],
    }
    result = Connections(SimpleNamespace(snapshot=lambda: saved)).snapshot().connections[0]
    assert result.version == 6 and result.status == "error"
    assert result.details["public_key"] == public
    assert "old unsafe append" not in result.details["setup_command"]
    assert "printf '\\n%s\\n'" in result.details["setup_command"]
    assert saved["connections"][0]["details"]["setup_command"] == "old unsafe append"


@pytest.mark.parametrize(
    "code, response, message",
    [
        (
            255,
            b"synthetic-private-output Permission denied (publickey).",
            "server rejected DevLoop",
        ),
        (255, b"synthetic-private-output Connection refused", "session could not be established"),
        (1, b"synthetic-private-output", "unexpected verification response"),
    ],
)
def test_ssh_diagnostics_never_expose_remote_output(tmp_path, monkeypatch, code, response, message):
    monkeypatch.setattr("devloop.integrations.ssh.host_key", lambda *_: "synthetic-known-key")
    adapter = SSH(
        PrivateStore(tmp_path),
        execute=lambda args, **kwargs: (code, response),
        resolve=lambda _: "203.0.113.1",
    )
    adapter.public_key()
    with pytest.raises(ConnectionFailure, match=message) as error:
        adapter.run(
            job(
                "verify",
                ssh={
                    "host": "synthetic.example.invalid",
                    "port": 22,
                    "username": "synthetic",
                    "base_path": "/srv/synthetic",
                    "host_fingerprint": "synthetic-fingerprint",
                },
            ),
            Progress(),
        )
    assert "synthetic-private-output" not in str(error.value)
