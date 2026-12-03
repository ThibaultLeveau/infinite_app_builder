"""One connection application service shared by HTML and API entry points."""

import hashlib
import re

from devloop.storage.workspace import WorkspaceError
from devloop.workflow import connections_contracts as c
from devloop.workflow.ssh_setup import ssh_setup_command


class Connections:
    def __init__(self, repository):
        self.repository = repository

    def snapshot(self):
        result = c.ConnectionsView(**self.repository.snapshot())
        for connection in result.connections:
            if connection.kind == "ssh" and (public := connection.details.get("public_key")):
                # Refresh instructions for keys created by an earlier release as well.
                connection.details = {
                    **connection.details,
                    "setup_command": ssh_setup_command(public),
                }
        return result

    def challenge(self, kind):
        return c.SetupChallenge(**self.repository.challenge(kind))

    def request(self, kind, data: c.ConnectionInput, key):
        allowed = {
            ("github", "start"): {"owner"},
            ("github", "complete"): {"code", "state"},
            ("github", "verify"): {"repository"},
            ("codex", "test"): {"model"},
            ("codex", "verify"): {"model"},
            ("ssh", "start"): {"ssh"},
            ("ssh", "verify"): {"ssh"},
        }.get((kind, data.action), set())
        if data.model_fields_set - {"action", "version"} - allowed:
            raise WorkspaceError("invalid_input", "Unexpected fields for this connection step.")
        if (data.action == "complete" and kind != "github") or (
            data.action == "test" and kind != "codex"
        ):
            raise WorkspaceError(
                "invalid_input", "This action is not available for that connection."
            )
        if data.repository.casefold() == "thibaultleveau/infinite_app_builder":
            raise WorkspaceError(
                "invalid_input", "DevLoop is the platform. Select a separate repository."
            )
        if kind == "ssh" and data.action in ("start", "verify"):
            if not data.ssh or not all((data.ssh.host, data.ssh.username, data.ssh.base_path)):
                raise WorkspaceError(
                    "invalid_input", "Enter the server, SSH user and workspace directory."
                )
            if data.action == "verify" and not data.ssh.host_fingerprint:
                raise WorkspaceError(
                    "invalid_input", "Paste the host fingerprint from your server console."
                )
            if data.ssh.credential_ref:
                raise WorkspaceError(
                    "invalid_input", "This setup creates its own dedicated SSH key."
                )
        secret = None
        if data.action == "complete":
            if not data.code or not data.state:
                raise WorkspaceError("invalid_input", "Return from GitHub to finish setup.")
            secret = {"code": data.code.get_secret_value(), "state": data.state.get_secret_value()}
            if not all(re.fullmatch(r"[A-Za-z0-9_-]{10,128}", v) for v in secret.values()):
                raise WorkspaceError(
                    "invalid_input", "The GitHub return code is invalid. Start again."
                )
        elif data.code or data.state:
            raise WorkspaceError("invalid_input", "Unexpected sign-in fields.")
        values = data.model_dump(mode="json", exclude={"code", "state", "version", "action"})
        fingerprint = {"action": data.action, "version": data.version, **values}
        if secret:
            fingerprint["code_hash"] = hashlib.sha256(
                str(sorted(secret.items())).encode()
            ).hexdigest()
        return c.ConnectionReceipt(
            **self.repository.enqueue(
                kind, data.action, data.version, values, secret, str(key), fingerprint
            )
        )
