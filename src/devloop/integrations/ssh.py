"""Explicit public-host SSH verification with a dedicated key and pinned host identity."""

import base64
import hashlib
import hmac
import ipaddress
import shlex
import socket
import tempfile

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from devloop.integrations.common import ConnectionFailure, command, connected
from devloop.integrations.directories import listing_result, remote_listing
from devloop.workflow.ssh_setup import ssh_setup_command


def public_address(host):
    addresses = {info[4][0] for info in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)}
    if not addresses or any(not ipaddress.ip_address(a).is_global for a in addresses):
        raise ConnectionFailure(
            "Use a public server address. Private, loopback and metadata "
            "addresses are not supported."
        )
    return sorted(addresses)[0]


def host_key(output, expected):
    for line in output.decode("ascii", errors="replace").splitlines():
        parts = line.split()
        if len(parts) != 3 or parts[1] != "ssh-ed25519":
            continue
        try:
            key = base64.b64decode(parts[2], validate=True)
            fingerprint = "SHA256:" + base64.b64encode(
                hashlib.sha256(key).digest()
            ).decode().rstrip("=")
            serialization.load_ssh_public_key(f"{parts[1]} {parts[2]}".encode())
        except ValueError:
            continue
        if hmac.compare_digest(fingerprint, expected.rstrip("=")):
            return f"devloop-target {parts[1]} {parts[2]}\n"
    raise ConnectionFailure(
        "Host fingerprint does not match. Verify it in your server "
        "console; do not bypass this check."
    )


class SSH:
    def __init__(self, store, execute=command, resolve=public_address):
        self.store, self.execute, self.resolve = store, execute, resolve

    def public_key(self):
        raw = self.store.read("ssh-key")
        if raw is None:
            key = Ed25519PrivateKey.generate()
            self.store.write(
                "ssh-key",
                key.private_bytes(
                    serialization.Encoding.PEM,
                    serialization.PrivateFormat.OpenSSH,
                    serialization.NoEncryption(),
                ),
            )
        else:
            key = serialization.load_ssh_private_key(raw, password=None)
        return (
            key.public_key()
            .public_bytes(serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH)
            .decode()
            + " devloop-connection"
        )

    def run(self, job, progress):
        action = job["action"]
        if action in ("cancel", "disconnect"):
            if action == "disconnect":
                self.store.delete("ssh-key")
            return {
                "status": "disconnected",
                "message": (
                    "Disconnected. Remove the devloop-connection key from "
                    "authorized_keys on your server."
                    if action == "disconnect"
                    else "SSH setup cancelled."
                ),
            }
        config = job["inputs"].get("ssh") or job["config"]
        if action == "start":
            public = self.public_key()
            return {
                "status": "needs_action",
                "message": "Authorize this key on your server, then verify the host fingerprint.",
                "details": {"public_key": public, "setup_command": ssh_setup_command(public)},
                "config": config,
            }
        if not self.store.read("ssh-key"):
            raise ConnectionFailure("Create a dedicated SSH key before checking this server.")
        probe = (
            'test -d "$1" || { printf "DEVLOOP_SSH_DIRECTORY_MISSING\\n"; exit 20; }; '
            'test -w "$1" && test -x "$1" || '
            '{ printf "DEVLOOP_SSH_DIRECTORY_DENIED\\n"; exit 21; }; '
            "command -v git >/dev/null || "
            '{ printf "DEVLOOP_SSH_GIT_MISSING\\n"; exit 22; }; '
            'printf "DEVLOOP_SSH_READY\\n"'
        )
        remote = (
            "sh -c " + shlex.quote(probe) + " devloop-check " + shlex.quote(config["base_path"])
        )
        if action == "directories":
            remote = remote_listing(config, job["inputs"]["path"])
        code, output = self.transport(config, progress, remote)
        if code == 255 and b"Permission denied" in output:
            raise ConnectionFailure(
                "The server rejected DevLoop's SSH key. Run the authorization command "
                "again as the SSH user shown below, then retry."
            )
        if action == "directories":
            return listing_result(config, code, output)
        failures = {
            (20, b"DEVLOOP_SSH_DIRECTORY_MISSING"): (
                "SSH sign-in succeeded, but the workspace directory was not found or is "
                "not accessible. Check the path and its parent directory permissions."
            ),
            (21, b"DEVLOOP_SSH_DIRECTORY_DENIED"): (
                "SSH sign-in succeeded, but the SSH user cannot write to or enter "
                "the workspace directory. Check its ownership and permissions."
            ),
            (22, b"DEVLOOP_SSH_GIT_MISSING"): (
                "SSH sign-in succeeded, but Git is not available. Install Git on the "
                "server and make it available to non-interactive SSH sessions."
            ),
        }
        if failure := failures.get((code, output.strip())):
            raise ConnectionFailure(failure)
        if code == 255:
            raise ConnectionFailure(
                "The SSH session could not be established. Check the server address, "
                "port, firewall and SSH service, then retry."
            )
        if code or output.strip() != b"DEVLOOP_SSH_READY":
            raise ConnectionFailure(
                "SSH returned an unexpected verification response. Check whether the "
                "account's login shell or forced command prevents the workspace check."
            )
        return connected(
            {
                "public_key": self.public_key(),
                "host": config["host"],
                "username": config["username"],
                "directory": config["base_path"],
                "fingerprint": config["host_fingerprint"],
                "checks": [
                    "Host identity",
                    "Key authentication",
                    "Directory permissions",
                    "Git available",
                ],
            },
            config=config,
        )

    def transport(self, config, lease, remote, **options):
        address = self.resolve(config["host"])
        lease.check()
        _, scanned = self.execute(
            ["ssh-keyscan", "-T", "5", "-p", str(config["port"]), "-t", "ed25519", address]
        )
        known = host_key(scanned, config["host_fingerprint"])
        lease.check()
        with tempfile.NamedTemporaryFile(mode="w", dir=self.store.root) as file:
            file.write(known)
            file.flush()
            args = [
                "ssh",
                "-F",
                "/dev/null",
                "-T",
                "-p",
                str(config["port"]),
                "-i",
                str(self.store.path("ssh-key")),
                "-l",
                config["username"],
                "-o",
                "BatchMode=yes",
                "-o",
                "LogLevel=ERROR",
                "-o",
                "IdentitiesOnly=yes",
                "-o",
                "IdentityAgent=none",
                "-o",
                "StrictHostKeyChecking=yes",
                "-o",
                "HostKeyAlias=devloop-target",
                "-o",
                "UserKnownHostsFile=" + file.name,
                "-o",
                "GlobalKnownHostsFile=/dev/null",
                "-o",
                "ConnectTimeout=8",
                "-o",
                "ConnectionAttempts=1",
                "-o",
                "ClearAllForwardings=yes",
                "-o",
                "ForwardAgent=no",
                "-o",
                "PermitLocalCommand=no",
                "-o",
                "RequestTTY=no",
                address,
                remote,
            ]
            return self.execute(args, include_stderr=True, **options)
