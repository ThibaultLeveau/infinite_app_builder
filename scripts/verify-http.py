"""Exercise the isolated stack's routes and persist/replay a synthetic workspace."""

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tests"))
from source_fixture import payload  # noqa: E402

base_url, revision = sys.argv[1:]
for path, marker in {
    "/": "DevLoop",
    "/health/live": '"status":"ok"',
    "/health/ready": '"status":"ready"',
    "/api/v1/status": '"execution_scope":"isolated_static_projects"',
    "/api/openapi.json": "DevLoop workspace API",
    "/documentation/": "Your workspace, explained.",
    "/documentation/usage/": "Use your workspace",
    "/documentation/technical/": "Technical guide",
    "/documentation/next-steps/": "Next steps",
    "/documentation/css/docs.css": ":root",
    "/documentation/search/search_index.json": "credential",
    "/static/app.css": ":root",
    "/settings": "Integrations",
}.items():
    with urllib.request.urlopen(base_url + path, timeout=10) as response:
        assert response.status == 200, path
        body = response.read().decode()
        assert marker in body, path
        if path.startswith("/health/") or path == "/api/v1/status":
            assert json.loads(body)["revision"] == revision, path
        print(f"PASS {path}")


def write(path, body, identity):
    # Stable across the restart within this disposable stack.
    request = urllib.request.Request(
        base_url + path,
        data=json.dumps(body).encode(),
        headers={
            "Content-Type": "application/json",
            "X-DevLoop-Api-Key": os.environ["DEVLOOP_OPERATOR_API_TOKEN"],
            "Idempotency-Key": str(uuid5(NAMESPACE_URL, "devloop-smoke-" + identity)),
        },
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        assert response.status == 201
        return json.load(response)


project = write(
    "/api/v1/projects", {"name": "Disposable smoke project", **payload(stable=True)}, "project"
)
with urllib.request.urlopen(base_url + f"/api/v1/projects/{project['id']}") as response:
    saved = json.load(response)
    assert saved["objective"] == project["objective"] and saved["enabled"] is False
print("PASS persisted objective, stopped state and idempotent replay")
try:
    urllib.request.urlopen(
        urllib.request.Request(
            base_url + "/api/v1/projects",
            data=b'{"name":"forged"}',
            headers={"Content-Type": "application/json", "Origin": "https://evil.example"},
        )
    )
except urllib.error.HTTPError as error:
    assert error.code == 403
else:
    raise AssertionError("Cross-origin browser writes must fail")
print("PASS cross-origin mutation rejected")
