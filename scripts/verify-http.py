"""Check real HTTP responses, revision, documentation, and read-only scope."""

import json
import sys
import urllib.error
import urllib.request

base_url, revision = sys.argv[1:]
for path, marker in {
    "/": "Your next build",
    "/health/live": '"status":"ok"',
    "/health/ready": '"status":"ready"',
    "/api/v1/status": '"scheduling_enabled":false',
    "/api/openapi.json": "DevLoop foundation API",
    "/documentation/": "DevLoop",
    "/documentation/usage/": "Usage guide",
    "/documentation/technical/": "Technical guide",
    "/documentation/next-steps/": "Next prompt",
    "/static/app.css": ":root",
}.items():
    with urllib.request.urlopen(base_url + path, timeout=10) as response:
        assert response.status == 200, path
        body = response.read().decode()
        assert marker in body, path
        if path.startswith("/health/") or path == "/api/v1/status":
            assert json.loads(body)["revision"] == revision, path
        print(f"PASS {path}")
try:
    urllib.request.urlopen(urllib.request.Request(base_url + "/api/v1/objectives", method="POST"))
except urllib.error.HTTPError as error:
    assert error.code == 404
else:
    raise AssertionError("Objective writes must not exist in the foundation")
