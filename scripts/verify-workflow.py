"""The packaged credential-free stack cannot authorize a project Goal."""

import json
import os
import sys
import urllib.error
import urllib.request
from uuid import uuid4

base = sys.argv[1]
assert base.startswith("http://127.0.0.1:")
assert os.environ["DEVLOOP_OPERATOR_API_TOKEN"].startswith("disposable-smoke-")
with urllib.request.urlopen(base + "/api/v1/projects") as response:
    project = next(p for p in json.load(response) if p["name"] == "Disposable smoke project")
request = urllib.request.Request(
    base + f"/api/v1/projects/{project['id']}/switch",
    method="PUT",
    data=json.dumps({"enabled": True, "version": project["version"]}).encode(),
    headers={
        "Content-Type": "application/json",
        "X-DevLoop-Api-Key": os.environ["DEVLOOP_OPERATOR_API_TOKEN"],
        "Idempotency-Key": str(uuid4()),
    },
)
try:
    urllib.request.urlopen(request)
except urllib.error.HTTPError as error:
    assert error.code == 422
    assert json.load(error)["error"]["code"] == "connection_required"
else:
    raise AssertionError("Missing Codex connection must not authorize work")
with urllib.request.urlopen(base + f"/api/v1/projects/{project['id']}/progress") as response:
    progress = json.load(response)
    assert not progress["enabled"] and not progress["working"] and not progress["releases"]
with urllib.request.urlopen(base + f"/projects/{project['id']}") as response:
    assert "data-loop-switch" in response.read().decode()
print("PASS one switch, stopped persistence and missing-provider authorization gate")
