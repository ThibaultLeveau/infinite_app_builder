"""Run/replay a synthetic workflow in the explicitly disposable smoke stack."""

import json
import os
import sys
import time
import urllib.request
from uuid import NAMESPACE_URL, uuid5

base_url = sys.argv[1]
assert base_url.startswith("http://127.0.0.1:")
assert os.environ["DEVLOOP_OPERATOR_API_TOKEN"].startswith("disposable-smoke-")


def request(path, data=None, identity=""):
    headers = {"Content-Type": "application/json"}
    if data is not None:
        headers.update(
            {
                "X-DevLoop-Api-Key": os.environ["DEVLOOP_OPERATOR_API_TOKEN"],
                "Idempotency-Key": str(uuid5(NAMESPACE_URL, "devloop-smoke-" + identity)),
            }
        )
    with urllib.request.urlopen(
        urllib.request.Request(
            base_url + path,
            data=json.dumps(data).encode() if data is not None else None,
            headers=headers,
        ),
        timeout=10,
    ) as response:
        return json.load(response)


project = next(p for p in request("/api/v1/projects") if p["name"] == "Disposable smoke project")
run = request(f"/api/v1/projects/{project['id']}/runs", {"scenario": "revision"}, "workflow")
deadline = time.monotonic() + 120
while time.monotonic() < deadline:
    snapshot = request(f"/api/v1/runs/{run['id']}")
    if snapshot["run"]["state"] in {"succeeded", "failed", "exhausted", "cancelled"}:
        break
    time.sleep(0.5)
assert snapshot["run"]["state"] == "succeeded", snapshot["run"]
assert snapshot["publication"]["simulated"]
assert len(snapshot["publication"]["commit_sha"]) == 40
assert any(n["state"] == "failed" and n["role"] == "verify" for n in snapshot["nodes"])
assert any(n["iteration"] == 2 for n in snapshot["nodes"])
assert snapshot["capacity"]["occupied"] == 0
with urllib.request.urlopen(base_url + f"/runs/{run['id']}") as response:
    assert 'id="workflow-snapshot"' in response.read().decode()
print("PASS real isolated workflow, revision loop, simulated publication and persisted replay")
