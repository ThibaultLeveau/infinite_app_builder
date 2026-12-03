"""Pinned Codex app-server auth and a fixed, bounded response check over stdio."""

import json
import os
import selectors
import shutil
import signal
import subprocess
import tempfile
import time
from contextlib import contextmanager
from urllib.parse import urlsplit

from devloop.integrations.common import ConnectionFailure, connected

CODEX_VERSION = "0.155.0"
DISABLED_FEATURES = (
    "shell_tool",
    "shell_snapshot",
    "multi_agent",
    "apps",
    "hooks",
    "goals",
    "remote_plugin",
    "memories",
    "view_image",
    "image_generation",
    "computer_use",
    "browser_use",
    "browser_use_external",
    "in_app_browser",
    "code_mode",
    "code_mode_host",
)


class RPC:
    def __init__(self, process, progress):
        self.process, self.progress = process, progress
        self.sequence, self.buffer, self.events = 0, b"", []
        self.received_bytes = 0
        self.selector = selectors.DefaultSelector()
        self.selector.register(process.stdout, selectors.EVENT_READ)

    def send(self, value):
        self.process.stdin.write(json.dumps(value).encode() + b"\n")
        self.process.stdin.flush()

    def receive(self, deadline):
        while time.monotonic() < deadline:
            self.progress.check()
            if b"\n" in self.buffer:
                line, self.buffer = self.buffer.split(b"\n", 1)
                return json.loads(line)
            if self.selector.select(timeout=0.3):
                data = os.read(self.process.stdout.fileno(), 65536)
                if not data:
                    raise ConnectionFailure(
                        "Codex stopped unexpectedly. Retry sign-in or check access."
                    )
                self.buffer += data
                self.received_bytes += len(data)
                if self.received_bytes > 2_000_000:
                    raise ConnectionFailure(
                        "Codex returned an unexpected response. Retry the check."
                    )
        raise ConnectionFailure(
            "Codex timed out. Retry, or check that device login is enabled in ChatGPT settings."
        )

    def call(self, method, params=None, timeout=30):
        self.sequence += 1
        identity = self.sequence
        self.send({"id": identity, "method": method, "params": params or {}})
        deadline = time.monotonic() + timeout
        while True:
            value = self.receive(deadline)
            if value.get("id") == identity and "method" not in value:
                if "error" in value:
                    raise ConnectionFailure(
                        "Codex could not complete this step. Check account access and retry."
                    )
                return value.get("result", {})
            self.handle(value)

    def handle(self, value):
        if value.get("method") in ("item/started", "item/completed"):
            item_type = value.get("params", {}).get("item", {}).get("type")
            if item_type not in ("agentMessage", "reasoning", "userMessage", "plan"):
                raise ConnectionFailure(
                    "The response check attempted a tool action and was stopped."
                )
        if "id" in value and "method" in value:
            # No tool, permission or credential request is approved by setup.
            self.send(
                {
                    "id": value["id"],
                    "error": {"code": -32601, "message": "Setup does not allow tools"},
                }
            )
            raise ConnectionFailure(
                "Codex requested an unsupported action. The connection check was stopped."
            )
        if len(self.events) >= 500:
            raise ConnectionFailure("Codex exceeded the connection check limit.")
        self.events.append(value)

    def wait(self, method, seconds, predicate=lambda _: True):
        deadline = time.monotonic() + seconds
        while True:
            for index, value in enumerate(self.events):
                if value.get("method") == method and predicate(value.get("params", {})):
                    return self.events.pop(index).get("params", {})
            self.handle(self.receive(deadline))


class Codex:
    def __init__(self, store, executable="codex"):
        self.store, self.executable = store, executable

    @contextmanager
    def client(self, progress):
        home = self.store.path("codex-home")
        home.mkdir(mode=0o700, exist_ok=True)
        # A controlled home/config, no operator environment, skills, hooks or MCP imports.
        config = 'cli_auth_credentials_store = "file"\nweb_search = "disabled"\n'
        config += 'sandbox_mode = "read-only"\napproval_policy = "never"\n'
        config += "[features]\n" + "".join(f"{name} = false\n" for name in DISABLED_FEATURES)
        config += "[analytics]\nenabled = false\n[feedback]\nenabled = false\n"
        config_path = home / "config.toml"
        config_path.write_text(config)
        config_path.chmod(0o600)
        with tempfile.TemporaryDirectory(prefix="devloop-codex-") as workspace:
            environment = {
                "PATH": "/usr/local/bin:/usr/bin:/bin",
                "HOME": str(home),
                "CODEX_HOME": str(home),
                "LANG": "C.UTF-8",
                "RUST_LOG": "off",
            }
            version = (
                subprocess.run(
                    [self.executable, "--version"],
                    env=environment,
                    capture_output=True,
                    timeout=5,
                    check=True,
                )
                .stdout.decode()
                .strip()
            )
            if version != f"codex-cli {CODEX_VERSION}":
                raise ConnectionFailure(
                    "The Codex service version is unsupported. Ask the operator to redeploy."
                )
            process = subprocess.Popen(
                [self.executable, "app-server", "--listen", "stdio://"],
                cwd=workspace,
                env=environment,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            rpc = RPC(process, progress)
            try:
                rpc.call(
                    "initialize",
                    {"clientInfo": {"name": "devloop", "title": "DevLoop", "version": "0.1.0"}},
                )
                rpc.send({"method": "initialized"})
                yield rpc, workspace
            finally:
                # The entire child process group goes away before another operation can start.
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait()
                except ProcessLookupError:
                    process.wait()
                rpc.selector.close()
                process.stdin.close()
                process.stdout.close()

    def run(self, job, progress):
        action = job["action"]
        if action in ("cancel", "disconnect"):
            home = self.store.path("codex-home")
            if action == "disconnect" and home.exists():
                try:
                    with self.client(progress) as (rpc, _):
                        rpc.call("account/logout")
                except (ConnectionFailure, OSError, subprocess.SubprocessError):
                    pass  # Removing local credentials must still work when the provider is down.
            if home.exists():
                shutil.rmtree(home)
            return {
                "status": "disconnected",
                "message": (
                    "Signed out of Codex on this workspace."
                    if action == "disconnect"
                    else "Sign-in cancelled. You can connect again."
                ),
            }
        with self.client(progress) as (rpc, workspace):
            if action == "start":
                login = rpc.call("account/login/start", {"type": "chatgptDeviceCode"})
                parsed = urlsplit(login["verificationUrl"])
                if (
                    parsed.scheme != "https"
                    or parsed.hostname != "auth.openai.com"
                    or parsed.username
                ):
                    raise ConnectionFailure("Codex returned an unexpected sign-in address.")
                progress.challenge(
                    {
                        "type": "codex_device",
                        "url": login["verificationUrl"],
                        "user_code": login["userCode"],
                    },
                    900,
                )
                result = rpc.wait(
                    "account/login/completed", 900, lambda p: p.get("loginId") == login["loginId"]
                )
                if not result.get("success"):
                    raise ConnectionFailure(
                        "Sign-in was declined or expired. Enable device login in ChatGPT "
                        "settings and try again."
                    )
            account = rpc.call("account/read", {"refreshToken": True}).get("account")
            if not account:
                raise ConnectionFailure("Sign in with ChatGPT before checking Codex.")
            if account.get("type") != "chatgpt":
                raise ConnectionFailure(
                    "Use the workspace's dedicated ChatGPT sign-in to connect Codex."
                )
            catalog = rpc.call("model/list", {"limit": 100}).get("data", [])
            models = [
                {"id": m["model"], "name": m["displayName"], "default": m["isDefault"]}
                for m in catalog
                if not m.get("hidden")
            ][:100]
            if not models:
                raise ConnectionFailure(
                    "No models were listed. Check your Codex account access and retry."
                )
            selected = job["inputs"].get("model") or job["config"].get("model", "")
            if selected and selected not in {m["id"] for m in models}:
                raise ConnectionFailure(
                    "That model is no longer listed. Choose an available model and retry."
                )
            selected = selected or next((m["id"] for m in models if m["default"]), "")
            details = {
                "account": account.get("email", "ChatGPT account"),
                "plan": account.get("planType", ""),
                "models": models,
                "model": selected,
                "response_verified": False,
            }
            if action == "test":
                thread = rpc.call(
                    "thread/start",
                    {
                        "ephemeral": True,
                        "cwd": workspace,
                        "model": selected or None,
                        "sandbox": "read-only",
                        "approvalPolicy": "never",
                        "baseInstructions": (
                            "This is a connection test. "
                            "Reply with the requested text only. Never use tools."
                        ),
                    },
                )["thread"]["id"]
                turn = rpc.call(
                    "turn/start",
                    {
                        "threadId": thread,
                        "input": [
                            {
                                "type": "text",
                                "text": "Reply exactly: DevLoop connection verified.",
                                "text_elements": [],
                            }
                        ],
                    },
                )["turn"]["id"]
                result = rpc.wait(
                    "turn/completed", 60, lambda p: p.get("turn", {}).get("id") == turn
                )
                if result["turn"]["status"] != "completed":
                    raise ConnectionFailure(
                        "Codex could not produce a response. Check plan usage and model "
                        "access, then retry."
                    )
                messages = [
                    event["params"]["item"].get("text", "")
                    for event in rpc.events
                    if event.get("method") == "item/completed"
                    and event.get("params", {}).get("item", {}).get("type") == "agentMessage"
                ]
                if not messages:
                    raise ConnectionFailure(
                        "Codex completed without a text response. Retry the check."
                    )
                details["response_verified"] = True
                # Preserve only evidence, never arbitrary provider text or hidden reasoning.
            return connected(details, config={"model": selected})
