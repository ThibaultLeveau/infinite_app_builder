"""Exercise the packaged connection service without any real account or remote target."""

import json
import os
import sys
import time
import urllib.request
from uuid import uuid4

base = sys.argv[1]
token = os.environ["DEVLOOP_OPERATOR_API_TOKEN"]


def request(path, body=None):
    headers = {"X-DevLoop-Api-Key": token}
    if body is not None:
        headers.update({"Content-Type": "application/json", "Idempotency-Key": str(uuid4())})
    req = urllib.request.Request(
        base + path, headers=headers, data=json.dumps(body).encode() if body is not None else None
    )
    with urllib.request.urlopen(req, timeout=10) as response:
        return json.load(response)


def connection(kind):
    return next(c for c in request("/api/v1/connections")["connections"] if c["kind"] == kind)


def run(kind, action, **values):
    request(
        f"/api/v1/connections/{kind}/actions",
        {"action": action, "version": connection(kind)["version"], **values},
    )
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        result = connection(kind)
        if result["status"] != "pending":
            return result
        time.sleep(0.5)
    raise AssertionError(f"{kind} connection operation timed out")


assert request("/api/v1/connections")["service_available"]
assert run("github", "start")["status"] == "needs_action"
challenge = request("/api/v1/connections/github/challenge")["data"]
manifest = json.loads(challenge["manifest"])
assert manifest["default_permissions"] == {
    "contents": "write",
    "issues": "write",
    "pull_requests": "write",
    "metadata": "read",
    "repository_creation": "write",
    "checks": "read",
    "statuses": "read",
}
assert manifest["hook_attributes"] == {"url": manifest["url"], "active": False}
assert not manifest["public"]
assert run("github", "disconnect")["status"] == "disconnected"
ssh = run(
    "ssh",
    "start",
    ssh={
        "host": "synthetic.example.invalid",
        "username": "synthetic",
        "base_path": "/srv/synthetic",
    },
)
assert ssh["status"] == "needs_action" and ssh["details"]["public_key"].startswith("ssh-ed25519 ")
assert "PRIVATE KEY" not in json.dumps(ssh)
assert run("ssh", "disconnect")["status"] == "disconnected"
codex = run("codex", "verify")
assert codex["status"] == "error" and "Sign in" in codex["message"], codex["message"]
assert request("/api/v1/status")["live_execution_enabled"] is True
print("PASS connection service: GitHub manifest, SSH key, unauthenticated Codex, cleanup")
