# Architecture

DevLoop is a single-operator development platform. It stores workspace records
and runs isolated fixture workflows plus explicitly configured static application cycles.
The platform and existing personal projects are never implicit targets.

[ADR 001](decisions/001-foundation.md) records the stack;
[ADR 002](decisions/002-workspace.md) records workspace writes and access;
[ADR 003](decisions/003-agent-workflows.md) records the approved fixture runner
and publisher boundary. [ADR 004](decisions/004-real-connections.md) approves
real connection onboarding and its dedicated credential service.
[ADR 005](decisions/005-github-publishing.md) adds reviewed GitHub writes and
a separate publisher credential volume. Earlier
decisions remain historical. [ADR 007](decisions/007-continuous-development.md)
extends these services with bounded continuous development and fixed SSH releases.

## Runtime

```text
Browser / script -> existing Caddy HTTPS + Basic-auth gate
                 -> verified operator assertion / separate API key
                 -> web:8000 -> shared workflow application services
                              -> storage transactions -> PostgreSQL
                              -> Jinja, local assets, built MkDocs guides

worker    -> cycle scheduling, deadlines, lease recovery -> PostgreSQL
runner    -> leased claims -> isolated disposable job containers -> validated results
publisher -> reviewed intents / validated cycle evidence -> GitHub + fixture simulation
          -> exclusive GitHub credential volume -> PostgreSQL checkpoints
connector -> leased setup / structured Codex roles / fixed SSH release -> evidence
          -> dedicated protected provider-credential volume
migrate   -> one Alembic chain -> PostgreSQL
```

Only the trusted host runner can access Docker. Web, worker and publisher are
separate containers without its socket. Target code runs solely in disposable
job containers. The broker reads database jobs and renews leases; scheduling
policy never runs inside an HTTP request. HTTP operations only persist requests
or read state. A separate worker maintains deadlines and publisher recovery.

## Module boundaries

`web` translates HTTP and renders UI. `workflow` defines validated requests,
application operations, graph expansion, revision policy and publication evidence
requirements. `storage` implements atomic state transitions, capacity locks,
lease fencing, database constraints and idempotency receipts. Neither imports
HTTP concerns. `agents` contains role prompts and validated output contracts.
`execution` owns the fixed container broker protocol, isolated fixture/static
checks and the trusted static release recipe. `integrations` implements real connection adapters; `connector.py` owns their
background process. It has a dedicated credential volume and outbound network,
without host home, Docker socket or operator access secrets. `settings.py` validates
process configuration. `docs_theme/` is the existing MkDocs presentation layer.

All durable work is in PostgreSQL: runs, nodes, edges, attempts, events, capacity,
heartbeats, result artifacts and simulated publications. Claim transactions lock
the capacity singleton and count active and reaping attempts across consumers.
External execution holds no database lock. Results cannot release a slot until
the container is gone and the current lease/generation is validated. The
[workflow guide](agent-workflows.md) specifies budgets and recovery behavior.

## Access and isolation

HTML and API share application logic. Browser writes require the canonical
origin and a signed CSRF cookie/token. Scripts use the operator API key behind
the existing gateway. Mutation receipts commit atomically with the operation.
Models do not authorize actions or choose release policy.

Local application/database ports bind to loopback. Hosted web joins the existing
proxy network and has no published host port. Database, worker and publisher use
the private internal network, with no published database port. The publisher
also joins the outbound network for GitHub API calls. Deployment resolves
the database's private bridge address for the trusted host broker. The broker runs
as a lingering systemd user service under the deploy account, using a protected
environment file and a per-revision installed package/migration directory. The
service does not import editable code from the working checkout. This account and
Docker access are trusted infrastructure, not an isolation boundary for target code.

The shared Caddy handler preserves Basic authentication and legacy subpaths,
strips the Basic password and overwrites operator identity/assertion headers.
Only web receives operator/CSRF secrets. The runner environment contains database
access and fixed execution settings, not operator/provider credentials. GitHub
publication credentials remain exclusive to the trusted publisher.

Job containers have no network or host mounts, no host home or engine socket,
no secrets, an unprivileged user, read-only root, dropped capabilities, and
bounded memory, CPU, processes, scratch, time and output. Startup probes and
integration checks verify effective isolation. Git worktrees or SSH access alone
are never treated as sandboxes. Jobs cannot select container-engine options.

## State and limits

Workspace records remain projects, folders, saved messages, profiles and loop
preferences. Starting a fixture run is a new explicit operation. Saving a profile
or loop preference does not start work. Only project concurrency applies to
already configured fixture runs; each run supplies its own budgets.

The fixture produces real Git changes and subprocess evidence with deterministic
agents. Fixture publication is simulated and labeled. Global `mode=live` still
fails validation; real application execution requires a per-project target and an
explicit start through Development. Provider setup remains independent. AI chat
replies and arbitrary target stacks remain outside the delivered scope. Operator-reviewed
GitHub issues and draft PRs with text-file commits are available separately. The [technical guide](technical.md#data-lifecycle)
describes retention, backups and constraints.

## Evolution rules

The versioned [workflow template catalog](workflow-templates.md) lives in
`workflow/templates.py`; role briefs belong to `agents/template_prompts.py`.
Project selection and objective extend existing loop settings and their shared
HTML/API transaction. Catalog access and saves queue no work and introduce no
work by themselves. Live execution follows ADR 007 and the separately saved target.

Reuse these boundaries. New storage, frameworks, services, authentication models
or trust/deployment boundaries require explicit agreement and a new ADR under
`AGENTS.md`. Roadmap entries alone do not authorize implementation. A live target
must be explicitly selected and must not silently activate saved preferences.


## Connection lifecycle

The connection service serializes short PostgreSQL transitions, keeps setup
exclusive per provider, supports up to three development turns, and renews leases.
Generation checks fence late results.
An exclusive credential-volume lock prevents duplicate services from sharing
provider state. External I/O never holds a database transaction. Sign-in challenges
expire; cancelled/interrupted work never becomes a verified connection.

GitHub uses a private App with issues, contents and pull requests write access,
plus metadata read and read-only checks/statuses for live release gates. Onboarding and all GitHub calls belong to the publisher;
discovery tokens are read-only and publishing tokens are restricted to one
selected repository. Codex owns an isolated
auth home and runs the fixed setup check or bounded structured role turns with tools disabled. SSH uses a
service-generated key, public destinations, pinned host keys and fixed read-only
probes and the fixed static release recipe. Target code executes only in isolated test jobs
and the application visitor’s browser; the SSH server executes trusted serving code. GitHub registration codes use a
public-key encrypted queue mailbox; private GitHub credentials remain in the publisher
volume; Codex/SSH credentials stay in their separate connector volume. App-server subprocesses receive no database or operator environment.

## Project sources

[ADR 006](decisions/006-project-sources.md) records the requested source-selection
extension within the existing boundaries. Projects require verified GitHub and
SSH profiles and retain their explicitly selected repository and remote path.
The connection queue carries per-operation discovery results and creation evidence;
SSH browsing belongs to the connector, GitHub discovery/creation to the publisher.
The GitHub App adds only the repository-creation permission. No authentication,
service, credential-volume or target-execution boundary changes.

## Continuous-development state

`development_loops`, `development_cycles` and `development_jobs` persist target
configuration, pinned context/artifacts, usage, deadlines, stage outputs and external
checkpoints. One active loop per repository and one running cycle per project are
enforced in PostgreSQL. All claims share the capacity lock; active/reaping static
jobs count against the same global/project limits as fixture jobs. Service ownership
and generation fencing apply to every result. External I/O never holds that lock.

The connector returns structured model proposals; the workflow validates every
transition. The publisher alone owns issue/branch/PR/merge writes and repository
scoped credentials. The connector transfers validated files through pinned SSH to
immutable releases and a fixed loopback static server; a preconfigured Unix socket
can connect a containerized proxy. Proxy/DNS changes are operator provisioning,
never model-selected commands. A saved previous release supports rollback. See
[workflow templates](workflow-templates.md) for boundaries and recovery behavior.

[ADR 008](decisions/008-parallel-decisions.md) introduced independent developer
jobs, disjoint file ownership and deterministic aggregation before the serialized
release. Issue #46 reduces its original five-developer ceiling to three. Operator decision revisions live in
PostgreSQL and fence obsolete work; the target's `DECISIONS.md` is a generated
artifact. This changes neither the credential owners nor the execution/deployment
boundaries. Codex and runner work share the existing capacity lock and limits.

Project changelogs are read-only projections of verified development-cycle releases.
Structured review notes and bounded recent-release context use existing cycle JSONB;
no duplicate release store or provider work is introduced in HTTP. New cycles require
user-facing notes at passing review, while release visibility still depends on
deterministic merge/deployment evidence. Continuous role briefs prioritize complete,
discoverable features and consume recent shipped history without changing the
recipe's stages, permissions, bounds or explicit start/pause contract.


Development token usage is accounting only (issue #48). Issue #52 adds explicit
per-project `unlimited` policy: cycle deadlines, call and correction caps apply
only to bounded projects. Concurrency, leases, cancellation, isolated-operation
watchdogs and release gates apply to every project.
Legacy token settings/allocations stay in existing PostgreSQL records without
enforcement; no new service, storage or trust boundary is introduced.

Release convergence uses the same accepted cycle scope and deterministic gates.
Review proposals separate actual blockers from optional later improvements; the
worker carries suggestions only from verified deliveries. Correction evidence
remains in cycle JSONB during repairs, while the development snapshot projects
the latest release through the existing changelog query. This adds no scheduler,
store or model authority over publication.


Failed verification/review now converges through one whole-candidate correction
owner (issue #54), with recent bounded repair history and separately retained TAP
failure blocks. Initial parallel batches remain disjoint. Deterministic policy
rejects unchanged candidates with an explicit diagnostic and still owns every release gate;
the model gains implementation scope, not tool, credential or release authority.
