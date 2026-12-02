# API guide

Every workspace operation is available under `/api/v1/`. HTML forms use the same
validation, transactions and application service as these endpoints.

## Access and requests

On the hosted domain, the existing Basic-auth gate still applies. Scripts also
send the separately provisioned operator key in `X-DevLoop-Api-Key`. This key is
not a GitHub/Codex credential and is not the proxy-assertion secret. Keep it out of
shell arguments, history, logs and committed files.

Browser clients use the verified proxy identity, a same-origin `Origin` (or
`Referer`), and the signed CSRF token from the rendered form. JSON requests use
`X-CSRF-Token` and the matching HttpOnly cookie. API-key requests do not need CSRF
cookies. There are no cross-origin API permissions.

Each write requires `Idempotency-Key: <UUID>`. Generate one key per intended
operation and reuse it only for identical retries. Reusing it for different input
returns 409. Successful retries return the original result, even after restart.
Failed transactions leave no receipt. Receipt retention currently matches the
workspace lifetime. Request bodies are limited to 64 KiB; send `Content-Length`.
JSON bodies reject extra fields.

## Routes

| Method | Route | Behavior |
| --- | --- | --- |
| GET / POST | `/projects` | List / create projects |
| GET / PATCH | `/projects/{id}` | Read / update project |
| GET / POST | `/projects/{id}/folders` | List / create folders |
| GET / POST | `/projects/{id}/chats` | List / create saved chats |
| GET / PATCH | `/chats/{id}` | Read / rename or move a chat |
| GET / POST | `/chats/{id}/messages` | List / append saved user messages |
| GET / PUT | `/projects/{id}/loop` | Read / save loop preferences |
| GET | `/integrations` | Read the three profiles, including unsaved defaults |
| PUT | `/integrations/{kind}` | Save `github`, `codex` or `ssh` profile |
| GET | `/status` | Phase, demo mode, unavailable execution/scheduling, revision |

Prefix the routes above with `/api/v1`. Chat listing accepts optional
`?folder_id=<UUID>`; folders must belong to the requested project. Without the
filter it returns every conversation in the project. Messages are chronological.
Lists return all matching records; pagination is not implemented in this
single-operator release.

Creation responds 201, reads/updates 200. Updates require the last observed
`version`. Unsaved integration/loop settings have version 0; successful saves
increment it. Chat messages also advance their conversation version.

The full schemas and constraints are at `/api/openapi.json`, with an interactive
reference at `/api/docs`. Health endpoints remain `/health/live` and
`/health/ready`; readiness checks the actual database migration revision.

## Examples independent of the UI

This Python example uses standard-library HTTP and reads the operator key from
an environment variable. Against the public domain, supply the existing gateway
credentials through a protected password manager or prompt. No credentials are
embedded in the example.

```python
import base64
import getpass
import json
import os
import urllib.request
import uuid

base = os.environ.get("DEVLOOP_URL", "http://localhost:8010")
headers = {"Content-Type": "application/json"}
headers["X-DevLoop-Api-Key"] = os.environ["DEVLOOP_OPERATOR_API_TOKEN"]
if base.startswith("https://"):
    username = input("Gateway username: ")
    password = getpass.getpass("Gateway password: ")
    headers["Authorization"] = (
        "Basic " + base64.b64encode(f"{username}:{password}".encode()).decode()
    )


def write(method, path, body, key):
    request = urllib.request.Request(
        base + "/api/v1" + path,
        data=json.dumps(body).encode(),
        method=method,
        headers={**headers, "Idempotency-Key": key},
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.load(response)


# Persist these keys if the calling process itself may restart during a retry.
project_key = str(uuid.uuid4())
project = write(
    "POST", "/projects", {"name": "Sample project", "repository": "example/sample"}, project_key
)
folder = write("POST", f"/projects/{project['id']}/folders", {"name": "Ideas"}, str(uuid.uuid4()))
chat = write(
    "POST",
    f"/projects/{project['id']}/chats",
    {"folder_id": folder["id"], "message": "Plan the first iteration."},
    str(uuid.uuid4()),
)
write(
    "POST",
    f"/chats/{chat['id']}/messages",
    {"body": "Keep the first change small."},
    str(uuid.uuid4()),
)
```

For local scripts, set `DEVLOOP_OPERATOR_API_TOKEN` on the web process as well as
the caller. Local browser forms need no such key. A profile save example is:

```json
{
  "kind": "github",
  "version": 0,
  "config": {"owner": "example", "credential_ref": "GITHUB_WORKSPACE_TOKEN"}
}
```

Send it with PUT to `/api/v1/integrations/github`. The response always includes
`connection_status: "not_connected"`. Profile kinds must match the path. Blank
reference names are valid; arbitrary tokens and extra secret fields are rejected.

A project loop save uses PUT `/api/v1/projects/{id}/loop`:

```json
{
  "version": 0,
  "instruction": "Improve the project one reviewed change at a time.",
  "cadence": "interval",
  "interval_minutes": 60,
  "max_iterations": 5,
  "max_runtime_minutes": 30,
  "stop_on_failure": true
}
```

The response always includes `execution_enabled: false`. Saving these values does
not schedule or authorize execution.

## Errors

Application errors use a stable envelope:

```json
{"error": {"code": "conflict", "message": "This item changed in another tab. Reload before saving."}}
```

| Status | Meaning |
| --- | --- |
| 401 | Operator assertion or API key missing/invalid; public gateway failures use its Basic challenge |
| 403 | Origin/CSRF check failed |
| 404 | Requested workspace record not found |
| 409 | Duplicate name, stale version or reused key with different input |
| 411 / 413 | Missing Content-Length / request too large |
| 422 | Invalid input, identifier, missing request key or cross-project folder |
| 503 | Database/schema temporarily unavailable |

Database details and submitted credential values are not returned in errors.
Standard HTTP routing errors and the outer gateway may use their own response
format. No execution, objective, deletion or provider-connection endpoint is
implemented.
