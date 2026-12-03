import os
import subprocess
import time
from uuid import uuid4

import pytest

from devloop.integrations.common import ConnectionFailure
from devloop.integrations.secrets import PrivateStore
from devloop.integrations.ssh import SSH

pytestmark = pytest.mark.integration


def docker(*args, input=None):
    return (
        subprocess.run(["docker", *args], input=input, capture_output=True, check=True, timeout=45)
        .stdout.decode()
        .strip()
    )


class Progress:
    def check(self):
        pass


def test_real_ssh_host_pin_authentication_and_workspace(tmp_path):
    image = os.environ.get("DEVLOOP_TEST_SSH_IMAGE")
    if not image:
        pytest.skip("Run make integration to build the disposable SSH server")
    assert image.startswith("local/devloop-ssh:integration-")
    name = "devloop-ssh-test-" + uuid4().hex[:12]
    network = name + "-network"
    docker("network", "create", "--internal", network)
    try:
        docker(
            "run",
            "-d",
            "--name",
            name,
            "--network",
            network,
            "--memory",
            "128m",
            "--cpus",
            "1",
            "--pids-limit",
            "32",
            image,
        )
        address = docker(
            "inspect", "--format", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", name
        )
        assert not docker("port", name)
        for _ in range(20):
            try:
                fingerprint = docker(
                    "exec",
                    name,
                    "ssh-keygen",
                    "-lf",
                    "/etc/ssh/ssh_host_ed25519_key.pub",
                    "-E",
                    "sha256",
                ).split()[1]
                break
            except subprocess.CalledProcessError:
                time.sleep(0.2)
        store = PrivateStore(tmp_path / "credentials")
        # A deliberately injected resolver is test-only; the production adapter rejects private IPs.
        adapter = SSH(store, resolve=lambda _: address)
        public = adapter.public_key()
        existing = SSH(PrivateStore(tmp_path / "existing"), resolve=lambda _: address)
        original = existing.public_key().encode()  # Deliberately no final newline.
        docker(
            "exec",
            "-i",
            name,
            "sh",
            "-c",
            "cat > /home/synthetic/.ssh/authorized_keys && "
            "chown synthetic:synthetic /home/synthetic/.ssh/authorized_keys && "
            "chmod 600 /home/synthetic/.ssh/authorized_keys",
            input=original,
        )
        config = {
            "host": "synthetic.example.invalid",
            "port": 22,
            "username": "synthetic",
            "base_path": "/srv/synthetic",
            "host_fingerprint": fingerprint,
        }
        job = {"action": "verify", "inputs": {"ssh": config}, "config": {}}
        setup = adapter.run({"action": "start", "inputs": {"ssh": config}}, Progress())
        setup_command = setup["details"]["setup_command"]
        # Execute the copyable command as the selected user, not a bespoke test
        # installer. Preserve an unterminated key, fix modes and retry unchanged.
        docker("exec", name, "chmod", "777", "/home/synthetic/.ssh")
        docker("exec", name, "chmod", "666", "/home/synthetic/.ssh/authorized_keys")
        for _ in range(2):
            assert fingerprint in docker(
                "exec", name, "su", "-s", "/bin/sh", "synthetic", "-c", setup_command
            )
        installed = docker("exec", name, "cat", "/home/synthetic/.ssh/authorized_keys")
        assert installed == original.decode() + "\nrestrict " + public
        assert (
            docker(
                "exec",
                name,
                "stat",
                "-c",
                "%a",
                "/home/synthetic/.ssh",
                "/home/synthetic/.ssh/authorized_keys",
            )
            == "700\n600"
        )
        assert existing.run(job, Progress())["status"] == "connected"
        result = adapter.run(job, Progress())
        assert result["status"] == "connected"
        assert result["details"]["public_key"] == public
        assert "Key authentication" in result["details"]["checks"]
        docker(
            "exec",
            name,
            "su",
            "-s",
            "/bin/sh",
            "synthetic",
            "-c",
            "mkdir -p '/srv/synthetic/project with spaces' && ln -s /tmp /srv/synthetic/outside",
        )
        listing = adapter.run(
            {"action": "directories", "config": config, "inputs": {"path": "/srv/synthetic"}},
            Progress(),
        )
        assert listing["details"]["directories"] == ["/srv/synthetic/project with spaces"]
        with pytest.raises(ConnectionFailure, match="inside"):
            adapter.run(
                {
                    "action": "directories",
                    "config": config,
                    "inputs": {"path": "/srv/synthetic/outside"},
                },
                Progress(),
            )
        with pytest.raises(ConnectionFailure, match="does not match"):
            adapter.run(
                {**job, "inputs": {"ssh": {**config, "host_fingerprint": "SHA256:" + "A" * 43}}},
                Progress(),
            )
        with pytest.raises(ConnectionFailure, match="workspace directory was not found"):
            adapter.run(
                {**job, "inputs": {"ssh": {**config, "base_path": "/missing-workspace"}}},
                Progress(),
            )
        docker("exec", name, "chmod", "555", "/srv/synthetic")
        with pytest.raises(ConnectionFailure, match="cannot write to or enter"):
            adapter.run(job, Progress())
        docker("exec", name, "chmod", "755", "/srv/synthetic")
        docker("exec", name, "mv", "/usr/bin/git", "/usr/bin/git-test-disabled")
        with pytest.raises(ConnectionFailure, match="Git is not available"):
            adapter.run(job, Progress())
        docker("exec", name, "mv", "/usr/bin/git-test-disabled", "/usr/bin/git")
        different = SSH(PrivateStore(tmp_path / "different"), resolve=lambda _: address)
        different.public_key()
        with pytest.raises(ConnectionFailure, match="server rejected DevLoop"):
            different.run(job, Progress())
    finally:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=30)
        subprocess.run(["docker", "network", "rm", network], capture_output=True, timeout=30)
