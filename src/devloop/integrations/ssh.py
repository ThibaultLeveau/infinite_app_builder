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
            authorized = shlex.quote("restrict " + public)
            setup = (
                "umask 077; mkdir -p ~/.ssh; touch ~/.ssh/authorized_keys; "
                f"grep -qxF {authorized} ~/.ssh/authorized_keys || "
                f"printf '%s\\n' {authorized} >> ~/.ssh/authorized_keys; "
                "ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub -E sha256"
            )
            return {
                "status": "needs_action",
                "message": "Authorize this key on your server, then verify the host fingerprint.",
                "details": {"public_key": public, "setup_command": setup},
                "config": config,
            }
        if not self.store.read("ssh-key"):
            raise ConnectionFailure("Create a dedicated SSH key before checking this server.")
        address = self.resolve(config["host"])
        progress.check()
        _, scanned = self.execute(
            ["ssh-keyscan", "-T", "5", "-p", str(config["port"]), "-t", "ed25519", address]
        )
        known = host_key(scanned, config["host_fingerprint"])
        progress.check()
        probe = (
            'test -d "$1" && test -w "$1" && test -x "$1" && '
            'command -v git >/dev/null && printf "DEVLOOP_SSH_READY\\n"'
        )
        remote = (
            "sh -c " + shlex.quote(probe) + " devloop-check " + shlex.quote(config["base_path"])
        )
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
            code, output = self.execute(args)
        if code or output.strip() != b"DEVLOOP_SSH_READY":
            raise ConnectionFailure(
                "SSH verification failed. Check the installed key, SSH user, "
                "writable directory and Git installation."
            )
        return connected(
            {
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
