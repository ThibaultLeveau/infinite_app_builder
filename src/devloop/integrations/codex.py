"Pinned Codex app-server auth and a fixed, bounded response check over stdio."

import json
import os
import selectors
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from contextlib import contextmanager
from urllib.parse import urlsplit

from devloop.integrations.common import ConnectionFailure, connected

CODEX_VERSION = "0.155.0"
DISABLED_FEATURES = (
    "shell_tool",
    "shell_snapshot",
    "multi_agent",
    "multi_agent_v2",
    "plugins",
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
)
# Final item/completed messages contain the complete response. These fragments
# are redundant; never suppress usage, item lifecycle or approval notifications.
TEXT_FRAGMENTS = (
    "item/agentMessage/delta",
    "item/plan/delta",
    "item/reasoning/summaryTextDelta",
    "item/reasoning/summaryPartAdded",
    "item/reasoning/textDelta",
)


class CodexTransientFailure(ConnectionFailure):
    """A provider interruption may be retried after subprocess cleanup."""


def turn_failure(turn):
    """Classify structured provider codes only; never expose raw provider text."""
    error = turn.get("error") or {}
    info = error.get("codexErrorInfo") if isinstance(error, dict) else None
    if info == "unauthorized":
        return ConnectionFailure("Codex authorization expired. Reconnect the dedicated account.")
    if info == "usageLimitExceeded":
        return ConnectionFailure(
            "Codex account usage is exhausted. Check plan usage before resuming."
        )
    if info in ("serverOverloaded", "internalServerError", "rateLimitExceeded"):
        return CodexTransientFailure("Codex is temporarily unavailable.")
    if isinstance(info, dict):
        for kind in (
            "httpConnectionFailed",
            "responseStreamConnectionFailed",
            "responseStreamDisconnected",
            "responseTooManyFailedAttempts",
        ):
            detail = info.get(kind)
            if not isinstance(detail, dict):
                continue
            status = detail.get("httpStatusCode")
            if status in (408, 500, 502, 503, 504) or (
                status is None
                and kind in ("responseStreamConnectionFailed", "responseStreamDisconnected")
            ):
                return CodexTransientFailure("Codex is temporarily unavailable.")
    return ConnectionFailure(
        "Codex did not complete its response. Inspect the saved operation before retrying."
    )


def completed_answers(events, thread_id, turn_id):
    """Collect scoped stable answer items once, without commentary or reasoning."""
    delivered = [
        event["params"]["item"]
        for event in events
        if event.get("method") == "item/completed"
        and event.get("params", {}).get("threadId") == thread_id
        and event.get("params", {}).get("turnId") == turn_id
        and event.get("params", {}).get("item", {}).get("type") == "agentMessage"
        and event["params"]["item"].get("phase") in (None, "partial_answer", "final_answer")
    ]
    items, identities = [], {}
    for item in delivered:
        identity = item.get("id")
        if identity is not None:
            if not isinstance(identity, str) or not identity:
                raise ConnectionFailure("Codex returned an invalid answer item identity.")
            content = (item.get("phase"), item.get("text"))
            if identity in identities:
                if identities[identity] != content:
                    raise ConnectionFailure("Codex returned conflicting completed item content.")
                continue
            identities[identity] = content
        items.append(item)
    if any(not isinstance(item.get("text"), str) for item in items):
        raise ConnectionFailure("Codex returned non-text answer content; no change was authorized.")
    return items


class RPC:
    def __init__(self, process, progress):
        self.process, self.progress = process, progress
        self.sequence, self.buffer, self.events = 0, b"", []
        self.received_bytes = 0
        self.max_received_bytes = 2_000_000
        self.max_events = 500
        self.usage = 0
        self.thread_id = None
        self.selector = selectors.DefaultSelector()
        self.selector.register(process.stdout, selectors.EVENT_READ)

    def send(self, value):
        try:
            self.process.stdin.write(json.dumps(value).encode() + b"\n")
            self.process.stdin.flush()
        except (BrokenPipeError, ConnectionResetError):
            raise CodexTransientFailure("The Codex response stream stopped unexpectedly.") from None

    def receive(self, deadline):
        while deadline is None or time.monotonic() < deadline:
            self.progress.check()
            if b"\n" in self.buffer:
                line, self.buffer = self.buffer.split(b"\n", 1)
                try:
                    value = json.loads(line)
                except ValueError:
                    raise ConnectionFailure("Codex returned an invalid protocol message.") from None
                if not isinstance(value, dict):
                    raise ConnectionFailure("Codex returned an invalid protocol message.")
                return value
            if self.selector.select(timeout=0.3):
                data = os.read(self.process.stdout.fileno(), 65536)
                if not data:
                    raise CodexTransientFailure("The Codex response stream stopped unexpectedly.")
                self.buffer += data
                if len(self.buffer) > 8_000_000:
                    raise ConnectionFailure("A Codex protocol message exceeds the transport bound.")
                self.received_bytes += len(data)
                if self.received_bytes > self.max_received_bytes:
                    raise ConnectionFailure("Codex exceeded the bounded protocol response limit.")
        raise CodexTransientFailure(
            "Codex timed out while preparing its response "
            f"(bytes={self.received_bytes}, events={len(self.events)}, tokens={self.usage})."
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
                        "Codex could not complete this step. Retry the saved operation."
                    )
                return value.get("result", {})
            self.handle(value)

    def handle(self, value):
        if value.get("method") == "thread/tokenUsage/updated":
            if (
                self.thread_id is not None
                and value.get("params", {}).get("threadId") != self.thread_id
            ):
                return
            usage = (
                value.get("params", {}).get("tokenUsage", {}).get("total", {}).get("totalTokens")
            )
            if isinstance(usage, int) and not isinstance(usage, bool) and usage >= 0:
                self.usage = max(self.usage, usage)
                if hasattr(self.progress, "model_usage"):
                    self.progress.model_usage(self.usage)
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
        # Check requests and account for usage before discarding transient events.
        if value.get("method") in (*TEXT_FRAGMENTS, "thread/tokenUsage/updated"):
            return
        if len(self.events) >= self.max_events:
            raise ConnectionFailure("Codex exceeded the retained event limit.")
        self.events.append(value)

    def wait(self, method, seconds, predicate=lambda _: True):
        deadline = None if seconds is None else time.monotonic() + seconds
        while True:
            for index, value in enumerate(self.events):
                if value.get("method") == method and predicate(value.get("params", {})):
                    return self.events.pop(index).get("params", {})
            self.handle(self.receive(deadline))

    def completed_turn(self, thread_id, turn_id, seconds):
        """Only a matching successful terminal event can authorize an answer."""
        result = self.wait(
            "turn/completed",
            seconds,
            lambda p: p.get("threadId") == thread_id and p.get("turn", {}).get("id") == turn_id,
        )
        self.progress.check()
        turn = result["turn"]
        if turn.get("status") != "completed":
            raise turn_failure(turn)
        # Terminal snapshots may repeat item/completed or supply missing items.
        # Reuse tool-policy checks and resolve repeated item IDs during parsing.
        for item in turn.get("items", []):
            self.handle(
                {
                    "method": "item/completed",
                    "params": {
                        "threadId": thread_id,
                        "turnId": turn_id,
                        "item": item,
                    },
                }
            )
        return turn


class Codex:
    def __init__(self, store, executable="codex"):
        self.store, self.executable = store, executable
        self.config_lock = threading.Lock()
        self.service_lock_fd = None

    @contextmanager
    def client(self, progress, *, goal=False, rpc_type=RPC):
        home = self.store.path("codex-home")
        home.mkdir(mode=0o700, exist_ok=True)
        # A controlled home/config, no operator environment, skills, hooks or MCP imports.
        config = 'cli_auth_credentials_store = "file"\nweb_search = "disabled"\n'
        config += 'sandbox_mode = "read-only"\napproval_policy = "never"\n'
        config += "[agents]\nenabled = false\n"
        config += "[tools.experimental_request_user_input]\nenabled = false\n"
        config += "[features]\n" + "".join(
            f"{name} = {str(goal and name == 'goals').lower()}\n" for name in DISABLED_FEATURES
        )
        # Current models compose dynamic/Goal tools through the JS tool dispatcher.
        # It has no Node/filesystem API; empty environments disable all native host tools.
        config += "code_mode = true\ncode_mode_host = true\n"
        config += "[analytics]\nenabled = false\n[feedback]\nenabled = false\n"
        config_path = home / "config.toml"
        with self.config_lock:
            temporary = home / "config.toml.pending"
            temporary.write_text(config)
            temporary.chmod(0o600)
            temporary.replace(config_path)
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
                # Surviving children retain the service lock after a connector crash.
                pass_fds=(() if self.service_lock_fd is None else (self.service_lock_fd,)),
            )
            rpc = rpc_type(process, progress)
            try:
                rpc.call(
                    "initialize",
                    {
                        "clientInfo": {"name": "devloop", "title": "DevLoop", "version": "0.1.0"},
                        "capabilities": {
                            "experimentalApi": True,
                            "optOutNotificationMethods": list(TEXT_FRAGMENTS),
                        },
                    },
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
                try:
                    process.stdin.close()
                except (BrokenPipeError, ConnectionResetError):
                    pass  # Preserve the classified transport error after child cleanup.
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
                {
                    "id": m["model"],
                    "name": m["displayName"],
                    "default": m["isDefault"],
                    "reasoning_efforts": [
                        e["reasoningEffort"]
                        for e in m.get("supportedReasoningEfforts", [])
                        if isinstance(e.get("reasoningEffort"), str)
                    ][:10],
                }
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
                        "environments": [],
                        "cwd": workspace,
                        "model": selected or None,
                        "sandbox": "read-only",
                        "approvalPolicy": "never",
                        "baseInstructions": (
                            "This is a connection test. Reply with the requested "
                            "text only. Never use tools."
                        ),
                    },
                )["thread"]["id"]
                rpc.thread_id = thread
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
                rpc.completed_turn(thread, turn, 60)
                items = completed_answers(rpc.events, thread, turn)
                phased = any(item.get("phase") == "final_answer" for item in items)
                messages = [
                    item["text"] for item in items if not phased or item.get("phase") is not None
                ]
                expected = "DevLoop connection verified."
                if not messages or (
                    messages[-1].strip() != expected and "".join(messages).strip() != expected
                ):
                    raise ConnectionFailure(
                        "Codex did not return the expected response. Retry the connection check."
                    )
                details["response_verified"] = True
                # Preserve only evidence, never arbitrary provider text or hidden reasoning.
            return connected(details, config={"model": selected})
