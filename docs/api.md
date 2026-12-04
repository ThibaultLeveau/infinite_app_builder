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
| GET / POST | `/projects` | List / create projects using verified source selections |
| POST | `/project-sources` | Queue repository discovery, folder browsing or explicit repository creation (202) |
| GET | `/project-sources/{id}` | Poll the sanitized result of that source operation |
| GET / PATCH | `/projects/{id}` | Read / update project |
| GET / POST | `/projects/{id}/folders` | List / create folders |
| GET / POST | `/projects/{id}/chats` | List / create saved chats |
| GET / PATCH | `/chats/{id}` | Read / rename or move a chat |
| GET / POST | `/chats/{id}/messages` | List / append saved user messages |
| GET / PUT | `/projects/{id}/loop` | Read / save loop preferences |
| GET | `/workflow-templates` | List five versioned recipes, role briefs and availability |
| GET | `/workflow-templates/{template_id}` | Read one recipe (unknown ID: 404) |
| GET | `/integrations` | Read the three profiles, including unsaved defaults |
| PUT | `/integrations/{kind}` | Save `github`, `codex` or `ssh` profile |
| GET / POST | `/projects/{id}/runs` | Latest 100 runs / explicitly queue a fixture run |
| GET | `/runs/{id}` | Consistent graph, attempts, capacity, publication and ordered events |
| POST | `/runs/{id}/control` | Pause, resume or cancel with current version |
| GET / PUT | `/workflows/capacity` | Global occupied-slot limit and service availability / save limit |
| GET | `/status` | Workflow phase, fixture-only execution/scheduling, live execution false, revision |

Prefix the routes above with `/api/v1`. Chat listing accepts optional
`?folder_id=<UUID>`; folders must belong to the requested project. Without the
filter it returns every conversation in the project. Messages are chronological.
Workspace lists return all matching records. Run lists return the latest 100;
historical runs remain addressable by ID. There is no run-list pagination yet.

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
import time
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


def source(body):
    job = write("POST", "/project-sources", body, str(uuid.uuid4()))
    deadline = time.monotonic() + 130
    while job["status"] in ("queued", "running"):
        if time.monotonic() >= deadline:
            raise TimeoutError("Source service unavailable; inspect this job before retrying")
        time.sleep(1)
        request = urllib.request.Request(
            base + "/api/v1/project-sources/" + job["id"], headers=headers
        )
        with urllib.request.urlopen(request, timeout=10) as response:
            job = json.load(response)
    if job["status"] != "completed":
        raise RuntimeError(job["result"].get("message", "Source request failed"))
    return job


# Complete GitHub and SSH connection setup first. Inspect these results and
# explicitly select a returned repository name and directory.
github = source({"action": "repositories"})
ssh = source({"action": "directories"})
print(github["result"]["details"]["repositories"])
print(ssh["result"]["details"]["selectable"])
repository = input("Repository (owner/name): ")
directory = input("Remote directory: ")
# Persist these keys if the calling process itself may restart during a retry.
project_key = str(uuid.uuid4())
project = write(
    "POST",
    "/projects",
    {
        "name": "Sample project",
        "repository": repository,
        "directory": directory,
        "github_job_id": github["id"],
        "ssh_job_id": ssh["id"],
    },
    project_key,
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
  "template_id": "continuous_improvement",
  "template_version": 1,
  "objective": "Help users finish their daily tasks with keyboard-accessible journeys.",
  "instruction": "Improve the project one reviewed change at a time.",
  "cadence": "interval",
  "interval_minutes": 60,
  "max_concurrency": 2,
  "max_iterations": 5,
  "max_runtime_minutes": 30,
  "stop_on_failure": true
}
```

The response always includes `execution_enabled: false`. Saving these values does
not start execution. `max_concurrency` applies to future claims across explicit
fixture runs in this project; remaining preferences are not consumed by fixtures.

## Workflow templates

GET `/api/v1/workflow-templates` returns five recipes with stable `id`, `version`,
`name`, `summary`, `objective_hint`, `repeat_policy`, `repeat_description`, ordered
`stages` (key, title, owner, instruction, evidence) and `execution_available: true`.
GET `/api/v1/workflow-templates/continuous_improvement` returns one complete recipe.
Both require the usual operator access. Unknown IDs return 404.

Save the selected ID/version and objective using the loop PUT above with a new
`Idempotency-Key` and the current loop `version` from GET. IDs are
`continuous_improvement`, `feature_delivery`, `bug_repair`, `quality_tests`,
`performance`, or `custom` for preferences without a template. Only template
version 1 is supported. A nonblank objective (maximum 4,000 characters) is required
unless `template_id` is `custom`. Invalid IDs, versions, objectives and attempts
to set `execution_enabled` return 422. Stale versions or changed idempotency
payloads return 409; identical retries replay the committed response.

PUT replaces preferences: omitted fields take their documented defaults,
including `template_id: "custom"`, `template_version: 1`, `objective: ""`.
Read and retain the current fields when updating only one preference. This
preserves compatibility for existing clients but does not enable execution.
Execution is explicitly controlled through the application development endpoints below.

## Fixture runs and event cursors

Using the `write` helper above:

```python
run = write(
    "POST",
    f"/projects/{project['id']}/runs",
    {
        "objective": "Explore the fixture revision loop",
        "scenario": "revision",
        "priority": 2,
        "max_iterations": 3,
        "max_attempts": 2,
        "max_runtime_minutes": 5,
        "max_invocations": 50,
        "stop_on_failure": False,
    },
    str(uuid.uuid4()),
)
```

`objective` is a label for the fixed fixture scope, not executable instructions.
Scenarios are `success`, `revision`, `failure`. Iterations are bounded 1–10 per
task, attempts 1–3 per step, runtime 1–60 minutes including queue/pause, and total
invocations 1–200. Priority 1 is highest, 4 lowest. `mode` is always `fixture`.

GET `/api/v1/runs/{id}?after=0` returns the complete current graph and attempts,
plus up to 200 events in ascending sequence. Pass the returned `cursor` as `after`
to resume; drain pages while cursor is less than `run.sequence`. Each response
is a consistent current snapshot, not historical replay. An ahead-of-stream
cursor is clamped back to the current sequence. Negative cursors are rejected.
Graph edges have `dependency` or `revision` kinds. Result outputs include bounded
check evidence and source/diff artifacts. A publication has `simulated: true`.
No owner credential or provider secret is exposed.

POST `/api/v1/runs/{id}/control` with
`{"action":"pause","version":<latest run.version>}`; actions are `pause`,
`resume`, `cancel`. Control versions advance on graph events, so a concurrent
transition may return 409; refetch before a new intentional retry. Pausing lets
active steps finish; cancellation waits for cleanup. Terminal runs cannot resume.

PUT `/api/v1/workflows/capacity` with
`{"maximum":4,"version":<latest capacity.version>}`. Maximum is 1–16; occupied
includes expired attempts awaiting cleanup. Lowering it affects future claims.
GET also reports worker/runner/publisher online flags based on recent heartbeats.
These endpoints use the same authentication, CSRF, UUID idempotency keys and error
envelope as the workspace. `/api/openapi.json` contains exact schemas.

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
format. Arbitrary target stacks and workspace deletion are not implemented; static targets use explicit development controls.
Provider connection contracts are documented below.


## Real provider connections

The legacy `/integrations` contract describes saved, unconnected profiles. The
following contracts power **Workspace settings → Integrations** and use the same operator,
CSRF/API-key, UUID idempotency and stale-version rules as other workspace actions.

| Method / path | Result |
| --- | --- |
| `GET /api/v1/connections` | Service availability and three non-secret connection snapshots |
| `GET /api/v1/connections/{kind}/challenge` | Protected, expiring sign-in instructions; never cache/log |
| `POST /api/v1/connections/{kind}/actions` | `202` receipt with `job_id`, `kind`, `generation`; poll snapshots |

Every action supplies the latest connection `version` and an `action`. `start`
begins setup; `verify` rechecks; `cancel` fences pending work; `disconnect` removes
local access. GitHub `start` optionally accepts `owner` for an organization;
`complete` accepts the temporary `code` and `state` from GitHub; `verify` optionally
accepts a `repository` from the verified list. Codex `test` accepts an optional
catalog `model` and performs one fixed real response check. SSH `start`/`verify`
require an `ssh` object with host, port, username, base_path and (for verification)
host_fingerprint. Unexpected fields for an action are rejected.

Example JSON bodies, independent of the UI:

```json
{"action":"start","version":0}
```

```json
{"action":"verify","version":4,"repository":"example/target"}
```

```json
{"action":"start","version":0,"ssh":{"host":"server.example.com","port":22,"username":"devloop","base_path":"/srv/workspaces"}}
```

Reuse an Idempotency-Key only for identical retries. Receipts never contain
credentials or login challenges. `202` means queued, not connected. Snapshot
states are `disconnected`, `pending`, `needs_action`, `connected`, `error`;
`verification_current` additionally requires successful verification within
15 minutes. `details.response_verified` distinguishes Codex inference from sign-in.
A completed generation changes `version`. An unavailable service returns `503`;
conflicting/stale requests return `409`; invalid or expired input returns `422`.
Provider failures become an actionable connection error in the polled snapshot.
Connection endpoints do not start target coding or publication. The separate
reviewed publishing endpoints are described below.

## Reviewed GitHub publishing

All routes retain operator authorization and the usual CSRF or API-key rules.
Mutations require a UUID `Idempotency-Key`. HTML and API share the same service.

| Method and route | Contract |
| --- | --- |
| `GET /api/v1/github/publications` | Latest 100 requests; no secrets/checkpoints |
| `POST /api/v1/github/publications` | Save a draft for review (201), no GitHub write |
| `GET /api/v1/github/publications/{id}` | Saved request, status/version, result links |
| `POST /api/v1/github/publications/{id}/actions` | Queue `publish` or `reconcile` (202) |

Read `/api/v1/connections` first and use the selected GitHub repository and current
connection version. For example, prepare an issue:

```json
{"kind":"issue","repository":"your-account/your-target","connection_version":8,"title":"Improve setup instructions","body":"Document the required environment variables."}
```

For a PR, use `kind: "pull_request"` and include regular text files:

```json
{"kind":"pull_request","repository":"your-account/your-target","connection_version":8,"title":"Add setup notes","body":"A small documentation change.","files":[{"path":"docs/setup.md","content":"# Setup\n\nInstall dependencies first.\n"}]}
```

Inspect the returned saved draft. Confirm its UUID with a fresh request key:

```json
{"action":"publish","version":1}
```

Poll the individual resource. States are `draft`, `queued`, `running`, `completed`
and `attention`. Only `completed` confirms a real GitHub result. In attention,
submit `{"action":"reconcile","version":CURRENT_VERSION}` with a new key after
checking access. Duplicate keys replay the original receipt; reused keys with
changed input and stale versions fail with 409. Invalid/bounded input returns
422; an unavailable publisher returns 503. Reconciliation never blindly repeats
an uncertain issue/PR creation. See [recovery](integrations.md#publishing-recovery).

Titles allow 200 characters, descriptions 4,000, each file 12,000, up to 10 unique
paths with 24 KB combined UTF-8 content. The existing 64 KiB request-body cap also
applies. File contents preserve whitespace. Default branch, merge, workflow-file
updates and automatic execution are not API options. Status now reports
`operator_github_publishing_enabled=true`; static application execution is separately configured per project.

## Project source contracts

`POST /project-sources` accepts one of:

```json
{"action": "repositories"}
```

```json
{"action": "directories", "path": "/srv/workspaces/example"}
```

```json
{"action": "create_repository", "name": "new-project", "visibility": "private"}
```

Omit `path` to browse the configured SSH root. The creation owner is the connected
GitHub account; visibility is `private` by default or `public`. Names accept ASCII
letters, digits, dot, underscore and hyphen, up to 100 characters; `.`, `..` and
`.git` suffixes are rejected. Only creation accepts name/visibility. Each operation
requires both provider connections, operator/CSRF authorization and an idempotency
key. Only one source request per provider may be queued/running (409 otherwise).

Poll `/project-sources/{id}` for `queued`, `running`, `completed`, `failed` or
`cancelled`. A 202 receipt is not evidence that creation succeeded. Completed
GitHub results include `result.details.repositories` with `id`, `name`, `private`
and the installation ID. SSH results include `root`, `path`, `parent`, `directories`,
`selectable`, `truncated` and the non-secret target identity. Raw provider output
and credentials are never included. GET exposes only source operations, not
connection login jobs. Requests expire after two minutes; an interrupted external
creation is never automatically repeated.

`POST /projects` requires `name`, `repository`, `directory`, `github_job_id` and
`ssh_job_id`; `description` remains optional. Both jobs must be completed, from
the current connection generations, and finished within the last 15 minutes.
Selections must exactly match their verified results. Missing/unconnected
providers, invalid selections and expired evidence return 422; unavailable
services return 503. Successful projects include `source.repository_id`,
`source.installation_id` and `source.ssh` (host, port, username, fingerprint,
configured base path and selected directory). Existing projects return an empty
`source` object until a separate migration flow is introduced. PATCH preserves
source metadata and cannot change a verified repository.

A previous repository creation attempt for the same account/name prevents a new
POST with another key (409). Reusing the original key returns its receipt. If a
response was lost, refresh repositories and select the resulting repository, or
check GitHub before choosing a different name. The API never deletes an external
repository when project creation fails or the user cancels.

## Application development

All endpoints require operator access. PUT/POST require the same `Idempotency-Key`
and CSRF/API-key rules as workspace writes. There is no provider I/O in a request.

| Method | Path | Behavior |
| --- | --- | --- |
| GET | `/api/v1/projects/{id}/development` | Saved loop plus latest 30 cycles/jobs and bounded evidence |
| GET | `/api/v1/projects/{id}/changelog` | Paginated verified deliveries with user-facing notes; no provider calls or mutations |
| PUT | `/api/v1/projects/{id}/development` | Replace deployment configuration while stopped; never starts execution |
| POST | `/api/v1/projects/{id}/development/actions` | `start`, `pause`, `resume`, `stop`, `reconcile`, or `retry_candidate`; returns 202 |

Example using the `write` helper above, after saving a template/objective and
verifying all three provider connections:

```python
configuration = write(
    "PUT",
    f"/projects/{project['id']}/development",
    {
        "version": 0,
        "directory": "/srv/applications/game",
        "port": 18930,
        "public_url": "https://game.example.com",
        "proxy_socket": "",
        "max_model_calls": 20,
        "reasoning_effort": "xhigh",
        "codex_timeout_minutes": None,
        "parallel_developers": 3,
        "cycle_delay_seconds": 0,
        "idle_minutes": 30,
    },
    str(uuid.uuid4()),
)
started = write(
    "POST",
    f"/projects/{project['id']}/development/actions",
    {
        "version": configuration["version"],
        "action": "start",
    },
    str(uuid.uuid4()),
)
```

Get the latest `loop.version` before each control/configuration save. Identical
retries replay the original receipt; changed payloads/stale versions return 409.
Invalid targets, missing verified connections or exhausted reconciliation budgets
return 422/409 with an authored error. The directory must be a separate canonical
child of the connected SSH workspace; DevLoop and hidden paths are forbidden.
Ports are 1024–65535; public origins are separate HTTPS origins without credentials,
paths or queries. Optional proxy sockets end in `.sock` and require preprovisioning.
Model calls are 4–100; there is no reported-token limit. Settings include
parallel developers 1–3, cycle delay 0–3,600 seconds,
and idle delay 5–10,080 minutes. Connection generations, repository identity and
configured model are captured by the server, not accepted from clients.
`codex_timeout_minutes` is optional: omitted or `null` disables the per-response
timeout (the default, including legacy configurations). An integer from 1 to 1440
enables it in minutes. This applies to every Codex role and is pinned for the
cycle. Save while stopped; existing explicit cycle deadlines, model-call limits,
lease checks and cancellation remain enforced. The cycle view exposes its
`codex_timeout_minutes` independently of the current saved settings.

`reasoning_effort` accepts `low`, `medium`, `high`, `xhigh` (default), or `max`.
The connector checks support in the connected model catalog before starting each
turn; an unavailable model or unsupported explicit effort stops the stage without
a silent fallback. Saving configuration never starts a cycle.

Loop states are `stopped`, `running`, `paused`, `attention`. Cycle states are
`running`, `succeeded`, `idle`, `attention`, `cancelled`; stage job states additionally
include `queued` and `reaping`. Returned context contains issue/PR/release links,
verification and review evidence, but excludes candidate source copies and internal
checkpoints. PostgreSQL retains those artifacts for reconciliation.

Cycle views expose the pinned `model` and `reasoning_effort` (`null` for legacy
cycles using the model default), plus `model_call_limit`, reported `tokens` and
`model_calls`. Cycle and job `token_limit` fields remain for compatibility and
return **0**, meaning no enforced token limit. Usage includes all roles, repeated
context and retries and is not the model context window.

`max_tokens` is deprecated and ignored. Older clients may send a nonnegative integer
or `null`; omit it in new requests. Saves normalize it to `null`. Old stored loop
configuration may still expose its original number, but it does not limit execution.
Existing cycle/job allocations and historical stop reasons are retained in storage;
they do not block reconciliation when the other execution checks pass. No automatic
restart occurs. Provider quotas, context windows, model-call and runtime limits,
lease/cancellation checks, and publication gates still apply.

Transient Codex inference failures keep the loop/cycle `running` and return the
interrupted job to `queued`. Its `ready_at` is the earliest retry time and `reason`
explains that no action is needed. There are at most two automatic retries per
job (30 seconds, then 120 seconds), within the original time, call and token
limits. Clients should keep reading the snapshot rather than post `reconcile`
while an automatic retry is queued. Successful sibling results are retained.
Permanent errors or exhausted retries use the existing `attention` state and
recovery fields. Pause defers a queued retry; Stop cancels it. This adds no action,
endpoint or state value.

Snapshots expose `reconcile_available`, `retry_candidate_available` and
`recovery_reason`. Only offer an action when its availability flag is true; flags
are advisory snapshots, and each mutation revalidates current state. When neither
action is available, `recovery_reason` explains cleanup, access changes or the need
to stop and start a fresh cycle. An expired/exhausted cycle cannot reconcile even
if it still has an interrupted job. For example, read the snapshot and send
`{"version": 8, "action": "reconcile"}` with a fresh idempotency key only when
`reconcile_available` is true. Individual parallel-call allocations can be
exhausted while the cycle still has budget for explicit reconciliation.

A pause allows the in-flight stage to finish and blocks new claims. Stop cancels
work but retains running-container capacity until cleanup. Reconcile inspects the
saved operation without blindly replaying external writes. Deadline/budget expiry
requires a fresh cycle; eligible unpublished candidates can use `retry_candidate`
as described below. Otherwise stop and start again. Configuration changes require stopping and
saving again. The continuous template repeats after successful release or idle
backoff; other templates stop after their single delivery/idle result.

When `retry_candidate_available` is true in the development snapshot, send
`{"version": 8, "action": "retry_candidate"}` with the current loop version and
a new idempotency key. This explicitly requests a new bounded cycle from the
retained unpublished candidate after its revision/time/model budget is exhausted,
or after two corrections returned the identical failing candidate.
It does not extend or reset the old cycle's charges or deadline. HTTP records the
intent; the worker creates the next cycle with the current saved limits. Pause
holds this request and stop cancels it. Repeated identical requests replay the
same receipt.

The target/configuration and operator decisions must be unchanged, execution
cleanup complete, and the cycle must not have reached publication, merge or deployment. A fresh
publisher snapshot must confirm the same repository and base SHA before any model
continues. A moved base stops for attention; no automatic rebase or publication
occurs. Previous failed evidence is historical context, never a passing gate.
The new candidate repeats development, isolated checks, review and release gates.
The old cycle retains its reason, usage and artifacts and links to the continuation.

`/api/v1/status` reports `execution_scope=fixture_and_static_targets` and
`live_execution_enabled=true`: execution still requires an explicitly configured
project and start action. Legacy loop preferences retain `execution_enabled=false`
because saving them itself never enables work. See [workflow templates](workflow-templates.md)
and [deployment](deployment.md#static-application-release-recipe) for the fixed
recipe, isolation and operational requirements.

## Project changelog

`GET /api/v1/projects/{id}/changelog?limit=20&before=42` returns
`{"entries": [...], "next_before": 18}`. Omit `before` for the latest entries;
pass the returned `next_before` as the next request's `before` until it is `null`.
Entries are ordered by descending project cycle number. The cursor is exclusive,
so new deliveries do not shift an older page. `limit` is 1–50 (default 20);
`before` is a positive cycle number. Invalid queries return 422, unknown projects
404, and missing operator access 401. A project with no releases returns an empty
list and `next_before: null`, even if it has no development configuration.

Each entry contains `cycle_id`, `number`, UTC `released_at`, `category` (`feature`,
`improvement`, `fix`, `maintenance`, or historical `update`), `title`, `summary`,
`how_to_try`, `notes_source` (`reviewed` or `legacy`), full Git `revision`, and
nullable `pull_request_url` / `application_url`. Links use the pinned delivery target;
the application URL opens its current version. Legacy entries retain their original
scope title, an explicit generic historical summary and empty `how_to_try`.
The API excludes source files, provider configuration, test logs and image payloads.
Text is plain text; clients must escape it when rendering HTML.

Only succeeded deployment cycles with matching verification/publication/deployment
digests, merge revision, release gates and readiness qualify. Review notes alone,
merged-but-unverified work, cancelled/idle/failed cycles and fixture simulations do
not qualify. History records verified deliveries, not a continuous availability
monitor; it does not import external releases or track when an operator last visited.

Using `base` and protected `headers` from the example above:

```python
path = f"/api/v1/projects/{project['id']}/changelog?limit=20"
while path:
    request = urllib.request.Request(base + path, headers=headers)
    with urllib.request.urlopen(request, timeout=10) as response:
        history = json.load(response)
    for update in history["entries"]:
        print(update["released_at"], update["title"], update["how_to_try"])
    cursor = history["next_before"]
    path = (
        f"/api/v1/projects/{project['id']}/changelog?limit=20&before={cursor}"
        if cursor is not None
        else None
    )
```

## Project decisions and parallel developers

`POST /api/v1/projects/{id}/chats` and `POST /api/v1/chats/{id}/messages` accept
`is_decision` (boolean, default `true`). The message and operator decision revision
commit with the same idempotency receipt. Set it to `false` for a note. Existing
messages are not retroactively made decisions. Message responses expose
`is_decision`. Every operator decision outranks analysis suggestions; the latest
request resolves conflicts. Saving does not start execution.

- `GET /api/v1/projects/{id}/decisions` returns `project_id`, `version`, `document`
  and generated `markdown` (version zero and empty content if none).
- `PUT /api/v1/projects/{id}/decisions` accepts `{"version": 2, "document": "Use a third-person 3D camera."}`
  with `Idempotency-Key`. It replaces the current document, retaining previous
  revisions. Stale versions return 409. Documents are bounded to 60,000 UTF-8 bytes;
  oversized appended requests return 422 and preserve the original document.
- `GET /api/v1/projects/{id}/decisions.md` downloads the current Markdown as
  `DECISIONS.md`. All three routes require operator access; normal CSRF/origin
  requirements apply to browser writes.

Development configuration additionally accepts `parallel_developers` (1–3,
legacy/new default 1) and `cycle_delay_seconds` (0–3600, new default 0). Example:

```json
{
  "version": 3,
  "directory": "/srv/apps/example-game",
  "port": 18930,
  "parallel_developers": 3,
  "cycle_delay_seconds": 0,
  "max_model_calls": 40
}
```

This uses the existing stopped-only `PUT /api/v1/projects/{id}/development`.
Project and global concurrency still constrain actual active jobs. Development
snapshots show each job's `batch` and `task` (title, instruction and owned paths),
with its real state. Decisions are pinned per cycle; a newer revision blocks
obsolete claims/publication except an already checkpointed merge, which is
finished/reconciled before the next cycle. No security or release gate is delegated
to the model or changed by a conversation.

### Effective parallelism and project guidance

Development loop responses include read-only `effective_parallel_developers`
(1–3), derived from saved configuration and the current ceiling. For example, a
legacy `config.parallel_developers: 5` remains readable with
`effective_parallel_developers: 3`; new PUT requests reject values above three.
Legacy queued assignments complete under the same runtime ceiling. New cycle
context pins the capped value and `project_guidance_version: 1`;
`guidance_findings` reports missing required architecture/agent files during
verification. Source contents remain excluded from public snapshots. These are
server-enforced policies of the existing start/save operations, not new endpoints.


### Development release progress

`GET /api/v1/projects/{id}/development` includes `latest_release`: either `null`
or the same verified `ChangelogEntry` shape returned by the project changelog.
It remains available when the last successful cycle is outside the latest 30
cycle snapshots. Each cycle includes `iteration` (build attempt, starting at 1)
and `attempt_limit` (the cycle's pinned maximum). An attempt is not a release.
`context.correction`, when present, contains `attempt`, `stage`, `summary` and
`findings` from the last failed checks/review; it persists during repair until
passing review. `context.review.follow_ups` holds optional ideas for later cycles.
Existing state values, authentication and explicit lifecycle actions are unchanged.

```bash
curl --fail --user "$DEVLOOP_BASIC_AUTH" \
  --header "X-DevLoop-Api-Key: $DEVLOOP_OPERATOR_API_TOKEN" \
  "$DEVLOOP_URL/api/v1/projects/$PROJECT_ID/development" \
  | jq '{latest_release, cycles: [.cycles[] | {number, state, iteration, attempt_limit}]}'
```

Only verified deployment creates a release entry; successful model jobs, test
retries, pending merges, idle checks and failed releases do not.


## Remove a project's development budgets

`PUT /api/v1/projects/{id}/development` accepts `unlimited: true` while stopped;
its default is false. This overrides cycle time, model-call and correction limits,
and disables the optional Codex response timeout for this project. Reported tokens
and calls remain recorded. Fixture runs keep their own budgets.

For an already configured project, including a running, paused or interrupted
cycle, use the same authenticated, versioned and idempotent action endpoint:

```bash
curl --fail-with-body --user "$DEVLOOP_BASIC_AUTH" \
  -X POST "$DEVLOOP_URL/api/v1/projects/$PROJECT_ID/development/actions" \
  -H "X-DevLoop-Api-Key: $DEVLOOP_API_KEY" \
  -H "Idempotency-Key: $(python3 -c 'import uuid; print(uuid.uuid4())')" \
  -H 'Content-Type: application/json' \
  -d '{"version": 12, "action": "remove_limits"}'
```

Read the current version first; stale writes return 409. This returns 202 and the
updated loop; it changes no workflow state or saved candidate. An interrupted
cycle still uses `reconcile` with the newly returned version after cleanup, or
`retry_candidate` when the last successful verification/review exhausted an old
correction budget. Pause and Stop continue to work. A configuration save alone
never starts work. Saving `unlimited: false` while stopped restores bounded policy
for future cycles.

For unlimited cycles, snapshots expose `deadline: null`, `model_call_limit: 0` and
`attempt_limit: 0` (zero means no enforced limit). `tokens`, `model_calls` and
`iteration` still report actual usage; stored legacy config is not an effective
limit. Connection/decision changes, invalid evidence, provider quota failures,
lease cleanup and deterministic release gates still block advancement.

New continuous analysis records `context.analyse.delivery` with `kind`,
`user_capability`, `discoverable_entry_point` and `priority_evidence`. Rejected
maintenance-only proposals appear as `context.selection_feedback` and return to
analysis before issue creation. Existing cycle responses stay compatible.
