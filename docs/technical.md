# Technical guide

The workspace uses the existing Python/FastAPI/Jinja/PostgreSQL stack. Durable
records and server-rendered forms now include concurrent fixture execution.
Local JavaScript/SVG adds the live graph without a frontend framework.

## Modules and request flow

| Path | Responsibility |
| --- | --- |
| `web/app.py` | App factory, headers, errors, health, static documentation |
| `web/pages.py`, `web/templates/`, `web/static/` | HTML forms, shared layout and small navigation enhancement |
| `web/api.py`, `web/workflows.py` | Versioned API, OpenAPI and workflow forms |
| `web/security.py` | Verified operator assertion, separate API key, signed CSRF tokens, body limits |
| `workflow/contracts.py`, `workflow/workspace.py` | Shared validation and workspace application operations |
| `storage/models.py`, `storage/workspace.py` | Records, transactions, locks, constraints and retry receipts |
| `storage/database.py` | Engine lifecycle and migration-aware readiness |
| `settings.py` | Validated environment configuration; secrets masked in repr |
| `workflow/runs.py`, `runs_contracts.py` | Deterministic graph/revision policy, budgets and publication evidence |
| `storage/runs.py`, `runs_models.py` | Durable graph, serialized claims, leases, capacity, events and reconciliation |
| `worker.py` | Separate deadline maintenance and expired publisher recovery |
| `runner.py`, `execution/docker.py` | Trusted host broker supervising bounded disposable containers |
| `execution/fixture_job.py`, `execution/fixture/` | Deterministic fixture agents, actual Git and subprocess checks; executed only inside isolated jobs |
| `publisher.py` | Trusted GitHub setup/publication and separate simulated fixture publication |
| `agents/` | Bounded fixture and live role contracts and prompts; provider I/O belongs to integrations |
| `integrations/`, `connector.py` | Real connection adapters, protected credential files and bounded background operations |
| `docs_theme/` | Matching MkDocs layout, CSS and local search |

HTML and API requests pass operator checks before accessing workspace data.
Browser writes also pass Origin and signed CSRF checks. Validated inputs enter
`Workspace`, then a repository transaction. A successful form redirects with 303
to the saved record. Invalid forms preserve submitted non-secret values and show
a useful message. Workflow starts persist a queued graph; neither entry point
executes jobs. Runner/publisher consumers claim work outside HTTP requests.

Python 3.13 and dependencies are locked by `uv.lock`; the validated uv version is
0.13.7. PostgreSQL uses major version 17. Application assets are local; Swagger’s
optional reference UI retains its CDN assets. Plain HTML forms work without
JavaScript. HTMX is not loaded because this release does not need partial updates.

## Navigation presentation

`web/templates/project_navigation.html` owns the six project destinations;
`project_settings_navigation.html` groups General, Loop settings and Fixture runs.
`web/pages.py:render` derives the active section from the rendered page, including
validation responses and nested chat/run pages. `/projects/{id}/conversations`
uses the existing chat/folder read operations; `/projects/{id}?folder=...` remains
a compatible filtered conversation view. These HTML destinations add no business
operation or API schema. The matching read contracts remain
`GET /api/v1/projects/{id}/chats` and `GET /api/v1/projects/{id}/folders`.
The sidebar's mobile focus containment and Escape behavior remain a progressive
enhancement; links/forms work without JavaScript.

## Configuration

`Settings` reads `DEVLOOP_` variables and optionally `.env`; environment wins.
The host runner deliberately ignores `.env`, accepting only its explicit environment.
Do not print rendered Compose configuration or completed environment files.

| Variable | Default / effect |
| --- | --- |
| `DEVLOOP_MODE` | `demo` only; live mode fails validation |
| `DEVLOOP_ENVIRONMENT` | `local`, `development`, or `test`; hosted web requires access secrets |
| `DEVLOOP_DATABASE_URL` | PostgreSQL psycopg URL, masked |
| `DEVLOOP_PUBLIC_BASE_URL` | `http://localhost:8010`; exact browser origin for CSRF; no path or credentials |
| `DEVLOOP_ALLOWED_HOSTS` | Local hostnames by default; host-header allowlist |
| `DEVLOOP_OPERATOR_PROXY_SECRET` | Hosted web’s trusted Caddy assertion secret, minimum 32 characters |
| `DEVLOOP_CSRF_SECRET` | Hosted web’s signing key, minimum 32 characters; local mode uses an ephemeral key |
| `DEVLOOP_OPERATOR_API_TOKEN` | Separate optional API credential, minimum 32 characters; required by the production overlay |
| `DEVLOOP_REVISION` | Source revision built into the image; default `development` |
| `DEVLOOP_DOCS_DIR` | `site`; image uses `/app/site` |
| `DEVLOOP_LOG_LEVEL` | `INFO`; worker logging level |
| `DEVLOOP_WORKER_POLL_SECONDS` | 2; validated 1–3600, maintenance caps actual sleep at 5 seconds |
| `DEVLOOP_RUNNER_IMAGE` | `local/devloop-runner:development`; resolved to an immutable image ID at startup |
| `DEVLOOP_RUNNER_SLOTS` | 4 local runner threads, bounded 1–16; database global/project limits also apply |
| `DEVLOOP_JOB_TIMEOUT_SECONDS` | 60, bounded 5–300; whole isolated job limit |

Compose-only variables include `DEVLOOP_PORT=8010`, `DEVLOOP_DB_PORT=55432`,
`DEVLOOP_POSTGRES_PASSWORD` and the immutable `DEVLOOP_IMAGE`. Local Compose
constructs its database URL using the `db` service. Production removes the web
and database host ports. The hosted broker connects to the private bridge address
resolved from this Compose project's database container. Only web receives operator/CSRF secrets; other services receive
no operator credentials. Integration profile fields are database records, not
process environment settings. Legacy references are not resolved. Real setup uses its own dedicated credentials.
`DEVLOOP_CONNECTION_STATE_DIR` defaults to `/var/lib/devloop-connections` and is
used only by the Codex/SSH connector. Never mount this volume in web/worker/publisher/jobs.
`DEVLOOP_GITHUB_STATE_DIR` defaults to `/var/lib/devloop-github`, mounted only
in the publisher. Neither service receives the other credential volume.

## Develop without rebuilding

```bash
uv sync --locked
cp .env.example .env
docker compose up -d db
uv run --locked alembic upgrade head
make build
uv run --locked uvicorn devloop.web.app:create_app --factory --reload --host 127.0.0.1 --port 8010
```

Use the canonical hostname from `DEVLOOP_PUBLIC_BASE_URL` in the browser so Origin
checks match. `make docs` serves the guides alone on `127.0.0.1:8011`; the workspace
link refers to that server’s root in standalone docs mode. In the packaged app,
`/documentation/` and `/` share the correct domain.

The wheel contains Python, templates and assets. The release image also contains
migrations, the Alembic configuration and built docs; a wheel is not a complete
deployment artifact. Never create schemas at application startup.

Production additionally installs a non-editable broker package and locked runtime
dependencies under `.deployment/runner-releases/<SHA>/.venv`, with a copy of that
revision's Alembic files. The service uses Python isolated mode and that release
as its working directory. Work in a later feature branch cannot change the
running/restarted broker's imports or migration head.

For the complete local stack use `make demo`: it builds both images, starts
Compose and runs the trusted broker in the foreground. In direct Python
development, start `python -m devloop.worker` and `python -m devloop.publisher`
in separate terminals, build `Dockerfile.runner`, and supply the runner’s explicit
loopback `DEVLOOP_DATABASE_URL` and image before `python -m devloop.runner`.
The broker must have Docker access. Never execute `fixture_job.py` on the host.

## Data lifecycle

Migration `0008_development_cycles` follows `0007_workflow_templates` and unchanged `0006_project_sources`,
`0005_publishing`, `0004_connections`,
`0003_workflows`, `0002_workspace`
and `0001_foundation`. Migration 0004 copies non-secret legacy metadata into disconnected
connection records; it never activates saved profiles.
The earlier workflow migration added project concurrency; existing preferences
and messages remain unchanged.

| Entity | Lifecycle and constraints |
| --- | --- |
| Projects | UUID, unique case-folded name, description, explicit repository, verified source JSONB, version |
| Folders | UUID, project FK, unique case-folded name per project; one level |
| Chats | UUID, project FK, optional composite folder/project FK, title and version |
| Messages | UUID, chat FK, nonempty plain text up to 12,000 characters, timestamp |
| Loop settings | One row per project; bounded preferences, version, template ID/version, objective up to 4,000 characters, 1–16 concurrent jobs across fixture and static jobs |
| Integration profiles | Exactly the allowed kinds; structured validated JSONB metadata and references, version |
| Mutation receipts | UUID key, SHA256 input/operation fingerprint, JSONB response snapshot and timestamp |
| Workflow capacity | Singleton row; global limit 1–16 and optimistic version |
| Runs | UUID, project FK, state constraint, priority 1–4, deadline, iteration/attempt/invocation limits, version and event sequence |
| Nodes / edges | Composite run/key identity; bounded iteration and attempts; both edge endpoints belong to the same run; dependency/revision kinds |
| Attempts | UUID, composite node FK, owner, lease/generation, bounded state, final reason; active/reaping retain capacity |
| Events | Per-run sequence primary key, committed with transitions; stable ordering for reconnects |
| Heartbeats | Per-kind/process identity with revision and last-seen time; UI online threshold 15 seconds |
| Publications | One simulated record per run; unique branch identity, actual commit SHA and artifact digest |

Workspace and workflow data are retained indefinitely. Results contain bounded
JSONB artifacts, diffs and check evidence; disposable job files are removed before
capacity release. Heartbeat history is also retained. No UI/API deletion
or archival is provided. Receipts contain a copy of the successful response,
which can include message text, and require the same protection as messages.

Migration 0007 preserves existing instructions, versions, cadence and bounds,
defaulting old selections to `custom`, template version 1 and an empty objective.
Database constraints restrict IDs/version and require an objective for a template.
Selections, objectives and receipt snapshots share loop-settings retention and
PostgreSQL backup/restore. They are non-secret operator content; no provider work
is enqueued. Catalog definitions are immutable versioned package content. Restore
the matching release and schema; downgrade drops the three new fields and is not
an automatic recovery procedure.

There is no scheduled receipt cleanup; deleting receipts would permit old requests
to execute again. Row cascade rules support a future deliberate lifecycle action,
not an exposed deletion feature. Do not manually delete records casually.

Every mutation atomically claims its receipt key with PostgreSQL conflict handling.
Concurrent retries wait for the first transaction and replay its committed result.
Rollback removes the claim together with the failed change. Parent/record locks
serialize relevant mutations; version checks prevent stale settings updates.
A shared capacity lock also serializes workflow claims and state transitions
across consumers. Leases use PostgreSQL time, not browser/runner clocks. Expiry
does not release a slot until container removal is confirmed. Snapshot reads take
the same short lock for graph/event consistency. This deliberately favors a
simple single-operator queue over high-volume throughput. A separate composite FK enforces folder ownership even if application validation
is bypassed. Name comparisons use Python case-folding with a database unique key.

Use pre-deployment custom-format backups and the restore procedure in
[deployment](deployment.md#backup-and-restore). Keep daily operator backups and
retain at least 30 days plus the backup before each release; do not delete the
last known-good backup. Store encrypted off-host copies under the operator’s
backup policy before relying on this workspace for irreplaceable content. An
automated off-host destination is not configured by this change. Local backups
alone do not protect against host loss.

Migration downgrade removes product tables and data, including workflow evidence.
Deployment never downgrades
automatically. The old foundation image will fail readiness against the new head;
prefer a reviewed forward fix. Restore is an explicit recovery operation.

## Checks

```bash
make check
make test
make build
make integration
make smoke
```

Unit checks cover HTTP contracts, operator authentication, CSRF, masked errors,
input limits and unsupported modes. Integration checks use a uniquely named
PostgreSQL container on a unique internal Docker bridge, with no published ports,
and refuse any database other than
`devloop_test`. They exercise migration/readiness, a new app instance, the active
worker, saved HTML/API flows, ownership constraints, concurrent retries and stale
versions. Real isolated fixture tests cover parallel branches, failure iterations,
stop-on-failure, exhausted budgets, lease fencing, actual container cleanup after
broker interruption/cancellation and a publication crash gap. Backup/restore
compares counts for all workspace/workflow entities. Cleanup removes only the
disposable test containers and image.

Smoke checks build the real image in an isolated Compose project, exercise pages,
docs, health, assets, saves and a real fixture revision run through a separately
installed broker package; restart web/worker/
publisher/runner and recheck persisted evidence and idempotent replay.
Its cleanup removes only the smoke stack and volumes. It also verifies that
GitHub and Codex/SSH credential mounts belong exclusively to their respective
services. The large pinned Codex tool layers are separate from application layers
so code releases do not duplicate that toolchain in the local build cache.

Integration/deployment runner checks use Linux Docker Engine host-to-bridge
access, matching the VPS and CI. Docker Desktop's VM networking does not expose
those private addresses directly to its host; use a Linux development/CI runner
for these checks. The local `make demo` path still uses loopback-published ports.

For browser verification, use `scripts/browser-check.cjs` and
`scripts/browser-workflows.cjs` with Playwright available
as development tooling. Set `PLAYWRIGHT_MODULE` to its module path and
`DEVLOOP_BROWSER_URL` to a disposable local preview. The script creates synthetic
records and captures screenshots; never point it at a real workspace. The journey
covers projects, folders, saved messages, profiles, loop settings, docs search,
mobile navigation and 320px overflow. Workflow journeys cover live updates,
pause/resume/reload, cancellation, exhaustion, concurrency saves, disconnected
recovery, keyboard evidence, zoom and reduced motion at 320/768/1440px. Inspect
the screenshots as well as assertions. See the script header for invocation.

CI runs check/test/build/integration/smoke on PRs and main with read-only GitHub
permissions and no deployment secrets. CI does not deploy; use the approved
[delivery procedure](deployment.md).


## Provider connection state

`connections` holds the three provider states, non-secret configuration/evidence,
verification time, optimistic version and expiring setup challenge. `connection_jobs`
holds request UUID, action, generation, sanitized input, encrypted callback mailbox,
lease owner/deadline, expiry and terminal state. `connection_service` holds independent
heartbeats, release revisions and mailbox public keys for connector (ID 1) and
GitHub publisher (ID 2). Foreign keys and status/kind
constraints enforce the allowed state space; all mutations reuse atomic receipts.
An advisory transaction lock serializes short connection transitions. Provider
I/O runs outside those transactions. One credential-volume file lock permits one
service. Provider setup allows one operation per Codex/SSH provider and is
exclusive with that provider’s development tasks. Four connector threads support
three Codex development turns and one SSH operation. One publisher thread
serializes GitHub setup and publishing. Expired leases
become retryable errors, never automatic sign-in or successful evidence.

Login challenges expire after at most 15 minutes; general status responses omit
them. Callback ciphertext expires with its job (20 minutes) and is cleared on
completion/cancellation/recovery. The authenticated challenge route also enforces
expiry while the service is offline. Sanitized connection/job history and receipts
are retained indefinitely. The service clears consumed challenges; backups may
still contain older challenges/ciphertext and must be protected.

Codex/SSH auth files and their mailbox key live in a dedicated mode-700 connector
volume with mode-600 files. GitHub App credentials and their separate mailbox key
live in the publisher volume with the same permissions. They are protected by service ownership, not
database encryption. Disconnect deletes the relevant local credential; external
revocation is described in the setup guide. Database backups alone cannot restore
connections. Back up the volume while the connector is stopped, protect local
archives at mode 600, and encrypt off-host copies. Restore a matching database and
volume or reconnect providers; never restore secrets into target jobs. Credential
rotation invalidates relevant checks; reverify after reconnecting.


The disposable connection browser harness is `scripts/test-browser-connections.sh`.
It also runs `scripts/browser-templates.cjs`: all five template saves/reloads,
objective validation, keyboard disclosures and responsive screenshots, plus a
JavaScript-disabled save against the same disposable workspace.
Set `PLAYWRIGHT_MODULE` to a local Playwright installation and optionally
`CHROMIUM_EXECUTABLE` and `DEVLOOP_SCREENSHOTS`. It creates its own PostgreSQL,
loopback preview and synthetic provider processes; test adapters are never shipped
in runtime images or selectable in production. It verifies all four setup pages at
320/768/1440px, callbacks, retries, cancellation and keyboard behavior. `make
integration` additionally verifies actual OpenSSH transport against a disposable
server, including the copyable authorization command with an existing key lacking
a final newline, idempotent retries, file permissions and distinct probe failures.
SSH diagnostics share the subprocess deadline and 64 KiB output bound; raw
provider output is classified inside the adapter and never persisted or logged.
`make smoke` exercises the pinned Codex binary without personal credentials.

## GitHub publication lifecycle

`github_publications` stores UUID, kind, repository name/immutable ID, installation
ID, verified connection version, title/body/files, status/version, owner/lease,
recovery checkpoints and result. Status and positive identity constraints apply.
Draft preparation writes only PostgreSQL. Confirmation requires current verified
write access and the same repository/installation; all requests use atomic
idempotency receipts. Claims/checkpoints share the short connection lock so a
connection change fences subsequent work. An already in-flight GitHub call cannot
be undone; reconciliation records its result without blindly repeating it.

Data and receipts are retained indefinitely, including submitted file contents.
The recent list returns 100 records; each UUID remains individually addressable.
A lost lease moves running work to attention. Explicit reconciliation reads
operation markers, stored commits and the unique branch. Uncertain issue/PR POSTs
are never automatically retried; Git objects are content-addressed and references
are create-only. Operator-reviewed draft publishing does not merge; continuous development has separate exact-head release gates. Repository trees
must fit the bounded API response and not be truncated; regular file modes are
preserved. Workflow paths, symlinks, submodules and directories cannot be replaced.

Migration 0005 invalidates previous GitHub connection state without touching
Codex/SSH setup. Reconnect under the publisher instead of copying credentials.
Back up PostgreSQL and both credential volumes with their services stopped;
restore only a matching release and the corresponding stores. Downgrading 0005
removes publication history and is never an automatic rollback.

## Project source lifecycle

Migration `0006_project_sources` adds `projects.source` and `connection_jobs.result`,
both non-null JSONB with empty defaults. Existing projects are preserved without
invented source metadata. The existing connection queue now accepts bounded
`repositories`, `directories` and `create_repository` operations; the same publisher
and connector own their respective credentials. These jobs retain the connection
generation but do not change global selection or verification status. Provider I/O
stays outside HTTP and database transactions. A two-minute deadline, 30-second
renewable lease and generation fence apply; the heartbeat marks interrupted source
operations failed without disconnecting a verified profile.

Source results and immutable project target snapshots are retained indefinitely
alongside existing receipts. Only successful results from the current provider
generation, no older than 15 minutes, authorize a project save. The same advisory
lock serializes setup changes and source validation; save and receipt are atomic.
Each project stores the GitHub repository/installation IDs and SSH host, port,
username, pinned fingerprint, configured root and selected path. These are context,
not execution authority. No clone, remote file write or target process is started.

Before creating a repository, the publisher records an attempted checkpoint.
The account/name is serialized across requests, including different idempotency
keys. A lost response or lease cannot trigger a second creation; discovery allows
the operator to select a repository that was created. No external delete/rollback
is attempted. Creation-only tokens never flow to publishing, discovery or target
code; existing publication tokens retain their repository restrictions.

SSH listings use a fixed quoted shell probe and NUL-delimited bounded output.
Physical paths must remain beneath the configured root; symlink entries are
excluded. At most 200 children are returned, with a truncation flag and direct-path
navigation. GitHub discovery is bounded to 1,000 repositories, with immediate
client-side name filtering. Large listings remain an explicit error or truncated
state rather than silently broadening access.

Back up these columns with the normal PostgreSQL archive and matching credential
volumes. The existing disposable restore check covers table counts; source tests
also check persistence, stale generations, receipts and ambiguous writes. Never
downgrade 0006 in production: it drops target and operation evidence. Prefer a
forward fix; restore only a matched, reviewed backup/release. Browser source
journeys run in `scripts/test-browser-connections.sh` with synthetic providers,
including a no-JavaScript form and 320/768/1440 layouts.

## Continuous-development implementation and lifecycle

Migration `0008_development_cycles` follows 0007 without rewriting prior migrations.
It adds three PostgreSQL tables:

| Entity | Contract and lifecycle |
| --- | --- |
| Development loops | One per project; immutable selected repository ID/config while active, optimistic version, state, cycle count, next wake time. Partial unique index allows only one non-stopped loop per repository. |
| Development cycles | Unique project/cycle number; pinned objective/template/configuration/base, bounded source/candidate and evidence, iteration/call/token counters, optional absolute deadline. Partial unique index allows one running cycle per project. |
| Development jobs | Ordered stage/consumer; queued/running/reaping/terminal state, owner/generation, 30-second renewable lease, external checkpoints, bounded output and reported token count. |

`workflow/development.py` is deterministic transition/release policy;
`agents/development.py` validates proposals. `storage/development.py` owns short
transactions under the existing capacity lock. Worker maintenance schedules
cycles and fences expired work. The existing publisher consumes GitHub stages;
the connector consumes Codex and fixed SSH stages; the host runner consumes test
stages. Connection versions and project identity fence stale claims/results.
No provider call or model invocation runs in HTTP or inside a database transaction.

Development has no cycle or per-call token limit. Claims do not reserve tokens;
usage cannot block peers, acceptance, automatic retries or reconciliation.
Input (including repeated context) and output usage reported by Codex remain
charged in full, cumulatively per invocation and across retries. Duplicate
cumulative reports are not charged twice; decreasing/invalid reports still fail.
This counter is neither a context-window limit nor a monetary invoice.

The deprecated API configuration field `max_tokens` accepts null or a nonnegative
integer for older clients; saves normalize it to null. Existing loop/cycle JSONB
and historical job allocations stay stored but have no enforcement effect.
Cycle/job views return `token_limit: 0` (no limit); new claims store zero in the
existing job column. No migration or backfill is required. Historical evidence and
existing PostgreSQL backup/restore remain intact. Provider quotas/context windows
and protocol size bounds remain separate constraints.

The optional `codex_timeout_minutes`, reasoning and cycle budgets are non-secret
values in the existing loop/cycle JSONB configuration. A save is allowed only while stopped, pins verified
connections and applies to future cycles; it never rewrites historical config,
usage or artifacts. No schema migration is required. Existing PostgreSQL backups
and restoration include these values; retain a matching release and schema.

An explicit `retry_candidate` action can preserve an unpublished candidate after
cycle limits are exhausted. The pending intent and continuation metadata use the
existing cycle JSONB, covered by the same indefinite retention and PostgreSQL
backup/restore policy. No schema migration is required. The worker revalidates
eligibility, cancels remaining queued jobs and creates exactly one new cycle under
the existing capacity lock. Old usage/deadline/history remain intact. A fresh
publisher snapshot must match the pinned repository/base; old verification is
kept only as historical evidence. Changed decisions/target/configuration, active
cleanup or publication-stage history reject reuse. Stop clears a pending request;
pause defers it. All existing verification and release gates run again.

The static test profile uses the same no-network/no-mount/no-secret Docker boundary,
with 768 MiB memory, one CPU, 256 processes, 16 MiB `/work`, 128 MiB `/tmp`, and
300 seconds maximum. Fixture limits remain unchanged. Both profiles are probed at
runner startup. Input is bounded to 1.5 MB and written non-blockingly while renewing
ownership; static-job output is bounded to 1 MiB (fixture output remains 128 KiB).
Node built-in tests and pinned Playwright
Core 1.65.2 / image Chromium run only in that isolated profile. Target test files
cannot select host commands, Docker options or publication policy.

Codex app-server 0.155.0 uses ephemeral read-only threads, tools disabled, the
verified configured model and `turn/start.outputSchema`. Each development turn
uses the effort pinned in the saved development configuration (`xhigh` by default
for new saves). The adapter validates the exact model and effort against its live
model catalog and sends `turn/start.effort`; unsupported selections stop before
starting a thread, without silently downgrading. Legacy cycles without this field
retain the catalog default when supported, otherwise leave it unspecified.
The requested model/effort are exposed in cycle snapshots; the effective effort
is retained in job output metadata. The connected model is not changed by saving
development settings. Connection checks also retain advertised effort options
as non-secret catalog metadata.
Only one complete schema-valid role answer is accepted after the turn completes.
Completion must match both the thread and turn; an answer item alone never completes
work. Completed item IDs are deduplicated, including repeated terminal snapshots.
A complete terminal final answer is preferred over preceding fragments or preamble;
multiple equivalent schema-valid answers are accepted. Stable answer fragments
(including multiple final items) may form one complete JSON object. Different
schema-valid proposals are never chosen between, and an invalid terminal answer
cannot fall back to an earlier proposal. Commentary, reasoning and foreign or
unscoped events cannot supply the answer. Terminal snapshots receive the same
tool-policy checks as streamed items. Usage is scoped to the requested thread.
The connection test additionally requires its exact requested acknowledgement.
See the [App Server model and turn contracts](https://learn.chatgpt.com/docs/app-server),
checked against the generated protocol schema of the pinned 0.155.0 binary.
Development turns have no per-response timeout by default. A project can pin
`codex_timeout_minutes` (1–1440); missing or null disables it, including legacy
configurations. The adapter passes an optional deadline to its receive loop,
which continues checking progress and renewing ownership even without traffic.
Cycle deadlines and call limits apply to bounded projects; cancellation always applies. Setup,
account and control RPCs keep their separate finite timeouts. Protocol
input/output/events remain bounded. Usage notifications accumulate durably, including
reconciled invocations; usage does not cancel the turn. No usage report means no
accepted result. Source/instructions reach Codex; provider configuration and
credentials do not enter model context or the subprocess environment.

Temporary Codex inference failures have two durable automatic retries, after 30
and 120 seconds. The adapter classifies timeouts, unexpected stream closure, and
failed-turn `codexErrorInfo.httpConnectionFailed.httpStatusCode` values 408, 500,
502, 503 and 504, broken transport writes, and completed tool-free turns with
missing, invalid or conflicting role answers. The pinned protocol's explicit
`serverOverloaded`, `internalServerError` and `rateLimitExceeded` also retry.
Response-stream connection/disconnection errors retry without an HTTP status or
with those temporary statuses; exhausted upstream attempts retry only with a
recognized temporary status. Generic 401/429 and account usage exhaustion do not
become retryable through text matching. Only authored diagnostics cross the boundary; provider error
text is never persisted. Unknown errors, authorization/quota failures, tool actions,
malformed protocol messages, contradictory content for the same completed item ID,
non-text answers, protocol/answer size bounds and execution cancellation are not retryable.
A rejected answer never advances the stage; a retry requests a fresh bounded role
turn from the same saved context. There are no extra hidden model repair calls.
The app-server may already retry internally; its `error` notifications do not
schedule another invocation while a turn is active.

The connector terminates the entire Codex subprocess group before requesting a
retry. Under the capacity lock, `finish` rechecks ownership, generation, lease,
cycle state, connections, decisions and limits, then requeues only the affected
job. The existing `ready_at` enforces backoff without occupying a worker thread or
capacity slot. The cycle stays running, completed sibling outputs remain saved,
and all peers must succeed before combined verification. Pause defers claims;
Stop cancels queued retries. For bounded projects, original deadlines and model-call
limits are never extended. Each new claim counts as another call; all reported
tokens stay charged to the cycle while the invocation counter resets. A timeout
with zero reported tokens does not prove that the provider incurred no usage.

At most two entries in `checkpoint.codex_retry_history` retain the failed
generation, authored reason, reported tokens and failure/retry timestamps. This
non-secret metadata shares existing job retention and PostgreSQL backup/restore;
no migration is required. Scheduled retries survive service restart. Unknown
in-flight outcomes on restart still require reconciliation. Exhausted retries
become Attention with the existing server-calculated recovery controls. Manual
reconciliation does not reset automatic retry history. Existing Attention cycles
are not restarted by deployment.

Localized changes can return `content: null` with `edits: [{before, after}]`
instead of retransmitting a complete file. Each nonempty `before` must occur
exactly once (including overlapping matches) in the current file; edits apply in
order to a copy. Missing files, stale/ambiguous anchors and mixed content/edit
modes fail without changing the source. There are at most 40 edits per file;
before/after text shares the existing 240 KB change bound. Intermediate and final
files retain the 64 KiB limit. Full contents and null-content deletion without
edits remain compatible. Ownership, operator decisions, candidate digests and
all verification/review/release gates apply to the reconstructed complete files.
No shell patch command or fuzzy matching is used. Timeout errors expose only
protocol byte/event/usage counts, never provider text.
The provider schema requires `edits` (an empty list for full contents/deletions),
while validation still accepts historical results without that field, following
the [required-field rule for structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs).

Model context contains the current candidate plus the pinned base revision and
original contents of every changed path (`null` for additions; a path absent
from current source is deleted). This reconstructs the complete change set across
revision attempts without trusting a model-written diff. Unchanged files are sent
once. Connection configuration/checkpoints are excluded. The existing 1.5 MB
encoded prompt limit still applies; oversized source/review context stops for
attention instead of silently truncating the diff.

Roles receive the verifier's actual capabilities. Generic browser checks do not
prove feature-specific behavior. The runner now retains actual generic JPEG
captures and optional feature captures, and Codex review receives them as image
inputs alongside the exact candidate and test evidence. Hashes alone remain
metadata, never visual-inspection proof. Target `*.test.mjs` files may make additional browser
assertions within the existing isolated Node test process: use `createRequire`
from `node:module` for `/opt/browser/node_modules/playwright-core`, Chromium at
`/usr/bin/chromium` and the fixed runner launch flags. Only container-local source
and loopback HTTP are available. Close resources and leave candidate files
unchanged; the entire Node test command has a 180-second watchdog. Report assertions
through TAP, never fabricated execution or visual-inspection claims. For a feature
capture, emit `t.diagnostic(JSON.stringify({capture: "label", image:
"data:image/jpeg;base64,..."}))` from a real Playwright screenshot. PNG is also
accepted. Prefer readable focused clips; allow room for the three generic captures.
Capture labels accept up to 100 Unicode characters, including French accents;
empty labels and control characters are rejected. Validation failures retain
their bounded reason so development can correct the evidence.
Image diagnostics are extracted before text is bounded to 6,000 characters,
so base64 cannot displace test failures. Long reports retain their beginning and
end with an explicit omission marker, preserving an early failure and final totals
instead of only later successes. Invalid/oversized evidence fails the check.

The combined evidence is limited to 12 images, 128 KiB each and 512 KiB decoded
total, 2048 pixels per edge and three million pixels per image. MIME, base64 and
image headers/dimensions are validated without fetching URLs or decoding pixels
on the host. Only inline PNG/JPEG is allowed; remote URLs, paths and SVG are rejected.
The connector validates the bounds again and sends image inputs only to review;
encoded image bytes are excluded from the text prompt. Model roles remain
tools-disabled; the runner alone executes target code. The pinned app-server's
`turn/start` image input is used; see [official input support](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations).

Captures are stored in the existing cycle/job JSONB evidence and covered by the
same indefinite retention and protected PostgreSQL backup/restore policy. Public
operator snapshots omit the binary image data and expose capture names, dimensions,
bytes and hashes. No file server, object store, new entity or migration is introduced.
Old cycles containing only hashes cannot retroactively claim image review.

The connector opts out of redundant text/reasoning fragments and discards any
that still arrive, after rejecting server requests and accounting for usage.
Completed output and lifecycle events remain available for validation; tool
events and requests still stop the turn. Development wire traffic is bounded
to 16 MB separately from the 300,000-byte final response and 5,000 retained events.
Setup retains its 2 MB wire limit. A stream limit leaves the cycle in attention;
after diagnosis, reconcile its saved stage within the original time/call budgets.

The publisher revalidates the immutable repository and installation, requests a
single-repository token and pins the default base. Issue/PR attempted checkpoints
prevent duplicate POSTs after ambiguous responses. Git objects are content-addressed;
branch updates are fast-forward only. Merge decisions require passing exact-head
checks/statuses, no outstanding requested changes, GitHub's clean mergeability and
successful protected merge. The merged tree must equal the tested tree before
SSH delivery. An externally merged or moved candidate requires attention.

All cycles, jobs, source artifacts, evidence and idempotency receipts are retained
indefinitely. The API/UI lists the latest 30 cycles with bounded evidence; source
copies are omitted from responses. There is no automatic archive/deletion API.
Plan database and target-release storage accordingly for continuous operation.
Backups include all three tables; the disposable restore check compares their
counts along with existing workspace tables. Restore a matching application,
schema and credential generation; verify external GitHub/server state and
reconcile interrupted writes before resuming. Never downgrade 0008 in production:
it drops execution/release history. Prefer a forward migration or a reviewed full
backup restoration while all consumers are stopped.

## Project release history

`storage/changelog.py` projects successful development cycles into the bounded
`workflow/changelog.py` contract shared by HTML and `/api/v1/projects/{id}/changelog`.
The query scopes the project, checks matching release evidence and selects only
note/link metadata rather than loading source/candidate JSONB. It fetches at most
`limit + 1` rows (limit 1–50), with an exclusive cycle-number cursor; the existing
unique project/number index supports history ordering. No model or provider call
occurs while reading a project or changelog.

New cycle context pins `release_notes_version=1` and the last ten verified releases
independently of the last five attempts. A passing review requires a validated
`release_note` with category, title (120 characters), summary (500) and how-to-try
text (400). New provider schemas require the nullable field; legacy stored reviews
may omit it. In-flight legacy cycles remain compatible. Older verified deliveries
receive an explicit generic summary, not generated retrospective claims. Text is
escaped by Jinja; links are derived from validated pinned targets.

Notes and bounded release context live in existing cycle JSONB, retain indefinitely
with the cycle, and are included in normal PostgreSQL backups/restores. There is
no new entity, migration, browser business state or synchronization job. Replaying
a stage updates its existing cycle; it cannot duplicate a release entry. Schema
remains `0009_parallel_decisions`. Read-only history has no effect on workflow
state, explicit start requirements or release policy. Browser coverage in
`scripts/browser-changelog.cjs` uses the disposable connection harness.

## Parallel development and operator decisions

Migration `0009_parallel_decisions` adds immutable `project_decisions` revisions
(unique project/version and optional source message, 60,000 UTF-8 bytes per current
document) and development job `batch`, `task`, and `token_limit` columns. Defaults
preserve legacy jobs and existing saved deployment configurations. The PostgreSQL
archive includes every revision and the full source message; retention is indefinite.
Consolidating a document creates a revision instead of deleting history. Restore
checks compare the new table count too. Never downgrade 0009 on a live database:
it removes decisions and task ownership evidence. Restore a matching release and
backup with all consumers stopped, or prefer a forward fix.

`parallel_developers` accepts 1–3. The connector has three Codex slots plus one SSH
slot, inside the existing service and credential volume. The connector keeps its
768 MiB memory limit and allows 512 tasks/threads. Five real generation turns
exceeded the intermediate 256-task limit despite initialization fitting; the observed memory peak remained
below 512 MiB. Smoke initializes three app-servers and ephemeral development threads
without credentials or network under the actual configured limits. Real generation
still requires separate live verification. Development reads the managed account without forcing parallel token refreshes; app-server retains
normal authentication renewal. See the [account/read contract](https://learn.chatgpt.com/docs/app-server#1-check-auth-state). Provider setup remains
exclusive with its provider's work. The capacity singleton serializes Codex and
runner claims against global/project limits and occupied fixture attempts. A
partition has disjoint exact file paths and shared interfaces. Developers see the
same candidate and their assignment; out-of-scope writes fail. Only the complete
batch advances to combined checks/review/publication. Failed peers cannot revive
a stopped cycle, and reconciliation retains successful peers and retries failed
assignments within the original budgets.

Model claims share concurrency capacity without token reservations. Usage remains
charged even when a result fails another gate. Progress rejection keeps the occupied
slot until provider cleanup/finish. Runtime expiry, connection/target changes and
service shutdown retain their specific reasons.

Recovery availability is calculated on the server under the capacity lock, using
the same eligibility checks as the action. Historical token stops are preserved;
they can now be explicitly reconciled if time, calls, connections, decisions and
cleanup permit. Worker maintenance does not rewrite token-stop reasons or restart
Attention, paused or stopped workflows. Exhausted runtime/call/revision bounds still
require an eligible saved-candidate continuation or a fresh cycle.
The connector terminates each Codex process group before confirming cleanup.
Cancelled/expired tasks retain capacity until confirmed cleanup. Codex subprocesses
inherit the service-volume lock; a new connector holding it can reconcile old
ownership without overlapping surviving processes.

All role contexts include the exact operator decision revision. New decisions
fence unpublished work at claim/progress/result boundaries under the shared lock.
The persisted `merge_attempted` authorization is the cut-over: finish/reconcile
that release first, then capture new decisions. Already sent provider calls cannot
be undone. Saving a decision wakes an already running idle loop but never starts
a stopped or paused loop. `DECISIONS.md` is generated from PostgreSQL before tests
and included in the tested digest and published tree. Its model modification is
rejected. If analysis proposes idling while the file is stale, synchronization
still proceeds through normal checks and release gates.

`cycle_delay_seconds=0` removes the artificial success cooldown (default for new
configurations). The worker's normal poll and real stage durations still apply.
Idle and failure behavior remains unchanged. Static Chromium enables SwiftShader
software WebGL with `--use-angle=swiftshader --enable-unsafe-swiftshader`; no host
GPU/device, network, mount, credential or Docker socket is exposed to targets.

## Development graph presentation

`web/development_graph.py` projects the existing `DevelopmentSnapshot` into five
visual phases and actual parallel developer nodes. It reads no providers and
adds no workflow state or release authority. Current revision jobs determine
checks and release progress; earlier scope/branch jobs remain valid and all
attempts remain accessible. A completed verifier/reviewer job with failing
evidence is shown as changes needed, not as a passing gate. Unreached stages in
idle, cancelled and interrupted cycles remain explicit.

The development page and authenticated progress fragment accept an optional
`cycle` number from the latest 30 snapshots (`0`/omitted follows the latest).
This is presentation selection; the documented read contract remains
`GET /api/v1/projects/{id}/development`. There is no new business API or schema.
Server-rendered links/details/history work without JavaScript. Local CSS and SVG
provide the responsive graph; `development.js` measures connections and polls
the existing fragment every three seconds with a ten-second request timeout.
Keyed DOM updates retain focused controls, node identity and open disclosures.
No browser storage is used. Missing/failed fragments retain the previous snapshot
with a visible stale indicator and stop animation; hidden pages suspend polling.
Motion is limited to actual running jobs, with pause and reduced-motion controls.

`tests/test_development_graph.py` covers parallel, revision, failure, idle and
inactive states. `scripts/browser-development-graph.cjs` runs in the existing
disposable connection harness and uses future-dated synthetic jobs that cannot
be claimed by providers. It exercises live updates with an open inspector,
keyboard focus, pause/resume, history, offline/reconnection, reduced motion,
no-JavaScript history and 320/768/1440px screenshots.

## Outcome scope and project guidance

Issue #46 sets a shared ceiling of three Codex turns in the connector and serialized
database claims, counting running and reaping jobs across projects. Global/project
limits can further reduce capacity. New partitions contain at most three assignments
and should use fewer when implementation, UI and tests are coupled. Legacy batches
with four/five already-queued assignments drain under this ceiling and aggregate
all outputs; stored ownership, costs and historical configuration are preserved.
New cycles clamp saved legacy parallelism to three. Current loop responses expose
`effective_parallel_developers`; the settings form uses that effective value.
Candidate continuation compares effective limits, preserving eligibility across
the ceiling change.

`workflow/project_guidance.py` discovers Markdown plans with an `architecture`
filename/directory component, including `ARCHITECTURE.md`, `ARCHITECTURE_PLAN.md`,
`docs/architecture.md` and `docs/architecture/README.md`. It discovers root and
nested `AGENTS.md` files, with each nested instruction scoped to its directory.
Their contents already belong to the bounded pinned source; model context adds
paths, scopes and missing-file findings without duplicating whole documents. If no
plan is present, create `docs/architecture.md`; if root instructions are absent,
create `AGENTS.md`. Existing plans use their existing locations, including empty
files that need filling. Other naming conventions should reference or consolidate
the project plan at one of these discoverable paths.

New cycle JSONB pins `project_guidance_version=1`. Missing/blank required guides
force a concrete analysis acceptance criterion even when the model proposes idle.
After isolated checks, missing/blank guides (including deleted scoped instructions)
send the candidate back through the normal bounded revision path; a passing model
review cannot override this gate. Review checks that technology choices, rationale,
file structure, responsibilities, interfaces and verification match the candidate,
and checks architectural/instruction compliance. Semantic quality remains a model
review responsibility, not a claim that filenames prove architectural correctness.
Guides are normal versioned target files, updated through the same tested PR and
release; no external docs store or implicit repository writes. Operator decisions
and fixed security/release policy take precedence over repository content.

Existing in-flight cycles keep their pre-upgrade guidance gate; new cycles,
including explicit candidate continuation, adopt it. Paused/stopped projects are
not started by the upgrade. JSONB and source copies share existing indefinite
retention, PostgreSQL backups and matched-release restoration; no migration or
new entity is required.


## Release convergence and repair evidence

A review's `findings` remain release blockers. Its `follow_ups` are at most ten
nonempty strings of 1,000 characters, optional for historical stored outputs but
required in new provider schemas. A passing review may retain optional follow-ups;
it still cannot have blocking findings. The worker takes suggestions only from
the latest verified release into `deferred_improvements`, independently of failed
or idle attempts. These are model proposals, never execution or release authority.

Failed verification/review records `correction` with the originating attempt, stage,
summary and bounded findings in the existing cycle JSONB. New development invalidates
old verification/review but retains these repair instructions until passing review.
The accepted analysis remains the same. Job history retains original evidence.
The snapshot adds `attempt_limit` per cycle and a nullable typed `latest_release`
using the existing changelog projection, without source or credential data. HTML
and `/api/v1/projects/{id}/development` share these fields. No migration or additional
store is introduced; normal PostgreSQL retention, backups and restoration apply.

On Node timeout, the verifier preserves bounded partial stdout/stderr (6,000
characters), omits capture payloads and still returns exit 124. Partial captures
are never accepted. Source-integrity failures list changed/missing/added paths;
byte comparisons also detect non-UTF-8 mutation without losing the diagnostic.
Neither change relaxes the isolated runner limits or verification gates.


## Explicit project cycles without budgets

Issue #52 adds `DevelopmentConfig.unlimited` (default false) and the existing
authenticated action contract gains `remove_limits`. The action locks capacity,
checks the project version, records an idempotency receipt and sets the flag on
that project's loop and current running/attention cycle. It disables its optional
Codex response timeout for subsequent calls; an already running call retains its
previously initialized response timer. It changes no state, target, candidate, peer outputs,
usage, external checkpoint or historical evidence. Reconciliation remains a
separate explicit action. Other projects and fixture budgets remain unchanged.

For opted-in cycles, progress/claim/maintenance/retry/resume do not enforce a
cycle deadline or call cap; verification/review may correct beyond the former
iteration limit. Snapshots expose `deadline: null`, `model_call_limit: 0` and
`attempt_limit: 0`; models receive null effective limits. Persisted legacy limits
and deadlines remain historical evidence. Cancellation, decision/connection fences,
cleanup, capacity, bounded transient-error retries, stop-on-failure and all release
gates still apply. Provider account quotas remain external to DevLoop.

Migration `0010_optional_cycle_limits` follows `0009_parallel_decisions`, permits
null development deadlines and changes the correction constraint to `iteration >= 1`.
It rewrites no rows. New unlimited cycles store no deadline. Existing PostgreSQL
backups include the policy, counters and candidates; retention remains indefinite.
Downgrade refuses data requiring the new schema instead of inventing deadlines or
truncating history. Use a forward fix or restore the matching pre-upgrade backup.

New continuous cycles pin `feature_focus_version: 1`. Analysis provides structured
`delivery` metadata: kind, user capability, discoverable entry point and priority
evidence. Maintenance-only proposals and missing classifications return to analysis
with feedback before an issue is created. An explicit operator request or critical
fix needs priority evidence; review checks those claims against source and decisions.
Legacy in-flight scopes and focused maintenance recipes remain compatible. Required
missing project guidance can still be established before feature work. The metadata
uses existing JSONB and shares its retention and backups.


## Whole-candidate corrections and complete failure diagnostics

Issue #54 routes failed verification/review directly to one developer job. The
transaction removes the old partition before queueing it, so corrections can edit
related application, test and documentation paths or add missing files. Initial
parallel batches retain disjoint ownership and must finish aggregation first;
already queued legacy developer jobs keep their assignments until their next
failed check. A queued legacy correction partition discards its proposed file
restrictions and rechecks old failed Node reports without extracted diagnostics
before handing off to the whole-candidate owner.
Generated `DECISIONS.md`, static-file validation, candidate size limits, leases,
capacity and publication gates remain enforced. The model still has no tools;
only the isolated runner executes tests.

The correcting model receives current checks, the accepted scope and at most three
compact prior correction records (attempt, source digest, blockers and attempted
repair summary). Current verifier capabilities override old infrastructure limits
quoted in assignments or source docs; real product requirements remain binding.
Historical findings are context, not fresh passing evidence. New development still
invalidates old verification and review. The existing actual-change validator still
rejects a proposal identical to the current candidate. Completion now reports an
explicit unchanged-candidate Attention reason instead of generic invalid evidence;
no redundant verification or release is queued. The existing reconciliation action
can retry the same saved stage within its original limits, retaining the candidate
and correction evidence. Unlimited cycles retain this guard too.

The Node verifier extracts up to 20 failing TAP blocks before reducing its display
log to 6,000 characters. Each block retains up to 2,400 characters, including the
assertion/location/stack where available; oversized blocks and excess failures are
explicitly marked as omitted. Capture payloads never enter these diagnostics,
including after timeouts or invalid visual evidence. Failures are diagnostic only:
exit codes, test counts, browser checks and source integrity still determine success.
Workflow repair findings keep these blocks alongside check output up to 48,000
characters, with an explicit omission marker. Legacy reports without extracted
failures remain readable; missing historic logs can only be recovered by rechecking
the saved candidate, never by inventing results.

These fields use existing cycle/job JSONB, indefinite retention and normal protected
PostgreSQL backups/restoration. No migration, service, credential, tool authority or
execution boundary changes. Deployment alone does not resume a paused project.
