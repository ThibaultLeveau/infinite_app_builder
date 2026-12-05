# Technical guide

DevLoop uses Python 3.13, FastAPI/Jinja, Pydantic, SQLAlchemy/Alembic and PostgreSQL
17. The web, worker, connector and publisher are separate Compose processes. A
trusted host runner brokers isolated containers. Dependencies are locked with uv;
no client-side framework or browser business storage is used.

## Development and checks

```bash
uv sync --locked
make check
make test
make build
make integration
make smoke
```

`check` verifies lock consistency, Ruff lint/format and shell syntax. Unit checks
cover HTTP/security, real adapter contracts, source validation and the Goal bridge.
Integration uses a disposable PostgreSQL instance and containers for migration,
reset preservation, leases, stop/resume, repeated cycles, SSH and proxy behavior.
Smoke builds the real packaged stack, checks effective credential boundaries,
native Codex protocol without credentials, service revisions, HTTP persistence and
restart. Synthetic results are never evidence of a real provider release.

Browser journeys use the installed Playwright module and Chromium:

```bash
PLAYWRIGHT_MODULE=/absolute/path/to/playwright-core \
  DEVLOOP_SCREENSHOTS=/tmp/devloop-screenshots bash scripts/test-browser-connections.sh
```

Alternatively set `DEVLOOP_BROWSER_IMAGE` to the built runner image to execute
Playwright with its packaged Chromium instead of local browser dependencies.

The harness owns disposable PostgreSQL and synthetic providers. It exercises
connections, source selection, persisted objectives, the switch and keyboard
navigation at 320, 768 and 1440px. Inspect the captured screenshots too.

## Data lifecycle

Alembic migrations form one chain ending at `0012_next_loop_priority`. Published
migrations remain unchanged. The reset migration deletes old project/workflow
entities and creates `cycles`, `loop_jobs`, `loop_tool_calls` and
`service_heartbeats`; `projects` now stores objective, target and desired on/off
state. `connections`, `connection_jobs`, `connection_service`, legacy integration
metadata and connection mutation receipts are preserved. Secret volumes are not
SQL data and are not touched by the migration.

Migration 0012 adds non-null `projects.next_loop_priority` with an empty default
and a database constraint limiting it to 4,000 characters. Existing projects,
active cycles, connections and retry receipts are preserved. Cycle context's
`priority` stores the consumed original request; old cycles without the key have
no priority. A consumed value stays with its cycle, including on cancellation.
Pending text and receipts are included in normal PostgreSQL backups; replacing
or clearing affects the project field only. There is no automatic expiration or
requeue. Explicit downgrade drops pending text but preserves cycle snapshots;
keep a pre-upgrade backup and restore the matching database/image for recovery.

The reset cannot be downgraded. Recover with matching pre-reset database,
credential archives, target archive and immutable images. Ordinary future
migrations must preserve connection and execution evidence. Deployment takes a
custom-format database backup and separate protected credential archives before
migration. `make integration` restores a synthetic dump and compares table counts.

Projects, cycles, jobs, command results, release history and receipts are retained
until an explicit operator lifecycle change. Long-running loops therefore consume
database storage. Back up the database together with connector Goal history and
both credential stores. No pruning job or off-host backup destination is configured.

## Contracts and safeguards

Progress pages and APIs project only cycle metadata and release receipts from
PostgreSQL. They never transfer saved source/candidate files just to display
status. Release cards read the existing completed publish/deploy job receipts;
even a small JSON projection from historical cycle context would decompress its
large artifacts inside PostgreSQL. Scheduler and lease checks also leave artifact
context unloaded; actual execution claims still receive the complete saved
workspace. Usage and completed command snapshots merge their changed JSON field
in PostgreSQL under the existing transaction lock, preserving other context.
Duplicate or older cumulative usage
reports do not rewrite context or increase tokens. No migration or history reset
is needed for this query/loading change.

Credential owners reuse a validated mailbox private key within their own process.
Every access still rereads the protected PEM file through the permission and
symlink checks; changed bytes require full cryptographic validation before use.
This avoids repeatedly validating the same 4096-bit RSA key on idle heartbeats.
The cache is neither shared nor persisted, and key replacement remains visible
without restarting the service. Credential volumes and ownership are unchanged.

Project creation requires recent completed source-discovery evidence. All writes
use UUID idempotency receipts; edits/switches also check the current version.
Server transactions share the connection setup lock so changing credentials fences
execution. One active cycle/project and one open job/cycle are unique partial
indexes. A lease does not limit runtime: progress renews it for as long as work runs.
The runner checks database ownership at most once per second while transferring
artifacts, so each pipe chunk does not reread the full candidate. Local shutdown
is checked on every poll; project Stop is observed within the normal polling cadence.
Cleanup accepts Docker's case variants for an already absent container, but still
fails closed on daemon/access failures or a different execution owner. A lost
container restores completed-command files on the next tool call without restarting
the broker. Integration checks exercise this with the actual runner, PostgreSQL and Docker.

Static candidates are regular UTF-8 files only, at most 2,000 files, 4 MB/file and
32 MB total. Paths exclude traversal, hidden metadata, workflows and symlinks.
Node dependencies are packaged in the runner; selected browser libraries can be
copied into the candidate. Temporary screenshots go in `/tmp` and are inspected
through the image tool. A tool response keeps the last 64 KiB of command output;
artifacts and protocol envelopes have transport bounds, not session budgets.

Native Goal APIs are `thread/goal/set`, `thread/goal/get` and persistent
`thread/resume`. `environments: []` prevents native host access. The only project
tools are PostgreSQL-mediated command/image operations in the sandbox. Model usage
is accounted by thread. Native `clock.sleep` notifications are accepted as
interruptible waits while background tests run; they grant no filesystem, network
or host execution capability and impose no cycle delay. Other native execution
items remain rejected. A generic check in a fresh container runs discovered Node
tests and responsive browser checks; Codex remains responsible for feature-specific
interaction tests and visual inspection before declaring its Goal complete.

The generic mobile tap allows up to 10 seconds for a real actionable control in
the isolated software-rendered browser. The previous 2-second allowance could
turn host/rendering delays into repeated game rewrites and full test campaigns.
This remains a functional check: covered controls, failed actions and browser
errors still fail. It does not certify performance on a player's device. Existing
source-digest, candidate-immutability, GitHub and HTTPS release checks remain in
force. Goal prompts reuse valid prior verification and finish after the feature
and affected regressions are checked; they add no session or retry budget.

The fixed SSH static server supports index/assets and health verification only.
Arbitrary host commands, backend applications, npm installation on the target host
and changes to DNS/proxy/authentication are unavailable. The legacy `mode=demo`
configuration guard still rejects an unspecified `live` execution mode; explicitly
configured project cycles use the approved static boundary independently.
