# Architecture

The delivered product follows [ADR 009](decisions/009-single-goal-loop.md): one
project objective, one on/off control and one continuous plan → Goal → release
workflow. Existing authentication, PostgreSQL and service boundaries remain.
Historical ADRs describe earlier products; they do not enable additional workflows.

## Responsibilities

| Boundary | Responsibility |
| --- | --- |
| `web/` | FastAPI HTTP, Jinja forms, status fragments and shared static styles |
| `workflow/` | Validated inputs and deterministic stage/release evidence rules |
| `storage/` | PostgreSQL transactions, desired state, leases, checkpoints and receipts |
| `agents/` | Short product planning/Goal prompts and isolated tool definitions |
| `integrations/` | Codex, GitHub and fixed SSH adapters; provider error classification |
| `execution/` | Disposable containers, file bridge, commands, browser checks and static recipe |
| `worker.py` | Schedule the next stage/cycle and detect abandoned ownership |
| `connector.py` | Exclusive Codex/SSH credentials; native Goal and SSH operation consumers |
| `publisher.py` | Exclusive GitHub credentials; discovery and trusted publication consumer |
| `runner.py` | Trusted host broker; only it talks to Docker |

HTTP never performs inference, target commands or publication. HTML and `/api/v1/`
share the same application service. PostgreSQL owns business state; the browser
only displays it. The model chooses a feature and implements it, but never chooses
publication authorization or weakens verification.

## Native Goals and isolation

The connector runs pinned Codex app-server 0.155.0. Thread and turn `environments: []`
disable its native filesystem/execution environment. Shell, plugins, external apps,
subagents, browser, image and memory tools are disabled. The Goal feature alone is
enabled for development. The model and `xhigh` support are verified against the
real catalog. No `tokenBudget`, local duration or continuation cap is provided.

`devloop_run` and `devloop_image` are application-owned dynamic tools. They queue
requests in PostgreSQL; the existing host runner executes them in a disposable
container. The model receives no host paths, credentials, Docker socket or database
access. Containers have no network, bind mounts or devices; their root is read-only,
UID/GID is 10001, capabilities are dropped and no-new-privileges is enforced.
Writable `/work` and `/tmp` are temporary. Runtime limits are 2 CPUs, 1.5 GiB RAM,
512 processes and 256 MiB for each writable mount, without an execution deadline.
Node, Python, Chromium, Playwright and Three.js are packaged in the image.

The broker inspects actual configuration and runs an effective isolation probe
before advertising readiness. A worktree alone would not meet this contract.
Only fixed trusted SSH code runs on the target host; generated target code is
served statically and never imported there.

## Persistence and ownership

A project has at most one active cycle and a cycle at most one unfinished stage.
Stages are snapshot, plan, develop, verify, issue, branch, publish, merge and deploy.
The UI groups them into plan/development/release. Successful deploy evidence must
match the checked source digest, merged Git revision and public HTTPS response.
Verification failures schedule another development job on the same native Goal.

Each project can hold one pending next-loop priority. The same scheduler/operator
transaction lock serializes saving, replacement, clearing and consumption. New
cycle creation snapshots the original text in cycle context, clears the pending
field and increments the project version in the same commit as the snapshot job.
An existing cycle never consumes it. Planning must follow that subject and the
native Goal receives the original request directly, without changing release
authorization. Stop/resume and recovery retain the immutable cycle input.
Progress reads use one consistent database snapshot, so concurrent consumption
cannot display a priority as both pending and already assigned to a cycle.

Leases are renewed during arbitrarily long work; they detect lost owners, not
session duration. Generation checks fence late responses. A lost lease enters
reaping and is not reclaimed until its consumer confirms process/container cleanup.
Provider locks prevent overlapping credential owners. Dynamic commands also carry
job generation and lease checks. Stop cancels children before releasing ownership.

Each completed command snapshots regular project files in PostgreSQL. A restart
restores that snapshot to a fresh container and resumes the saved Codex thread.
Native thread history is durable in the connector's existing protected volume.
Usage is cumulative per native thread, avoiding double counting resumed turns.
No automatic pruning removes unfinished candidates or release evidence.

## Publication and recovery

The trusted publisher uses repository-scoped GitHub App tokens, writes idempotent
operation markers and respects exact-head status/checks and branch protection.
External POST responses lost in transit are reconciled from saved checkpoints,
never blindly repeated. The connector deploys only the verified merged candidate
through the fixed static recipe, with atomic release pointers and rollback checks.
Provider limits or uncertain effects remain explicit errors requiring inspection.

No new service, storage engine, auth model, backend recipe or deployment topology
was introduced. Connections and their separate secret volumes survive migration
0011; old project/workflow records are deliberately reset. See
[technical details](technical.md) and [deployment recovery](deployment.md).
