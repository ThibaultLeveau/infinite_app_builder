# Agent workflows — execution proposal

**Proposed; architecture approval is pending.**
[Issue #5](https://github.com/ThibaultLeveau/infinite_app_builder/issues/5) tracks
concurrent agents, iterative workflows and a live graph. This document does not
enable execution. The deployed workspace remains unchanged.

## Workflow and roles

An operator starts an objective with success criteria and explicit limits. A
planner proposes a bounded dependency graph. Independent developers work in
separate checkouts; dependent tasks wait for verified predecessor results.
Deterministic checks and a read-only reviewer evaluate changes. A user agent
evaluates named journeys when an approved test environment is available.

```text
Objective -> Planner -> Developer A -> Checks -> Review A --+
                    |                                     |
                    +-> Developer B -> Checks -> Review B --+-> Integrate
                                                               |
                                                          Full checks
                                                               |
                                                        User journeys
                                                               |
                                                        Draft publication

Failed checks / requested changes -> bounded revision -> checks / review again
Missing access / exhausted limits -> visible blocked or exhausted state
```

The scheduler owns every transition and limit. A review approval is not
permission to publish, merge or deploy. Target publication ends at a draft PR;
automatic target merges and deployments require their own release-policy scope.
Existing loop preferences never start work merely because this feature ships.

## Execution boundary to approve

Keep the existing web, worker and PostgreSQL stack. Add a trusted runner broker
as a host service, outside all web and agent containers. Only this broker talks
to the container engine. Its interface accepts a recorded job identifier and
lease generation, never arbitrary container-engine options from an agent.

Each target job gets a disposable, unprivileged container and scratch checkout.
The broker fixes the image and bounds CPU, memory, process count, output and
wall-clock time. Job containers receive no host home, container-engine socket,
database credential, operator credential or publisher credential. Build/test
jobs have no network by default. Provider access must be explicitly scoped and
verified before live mode is permitted; saved references do not establish a
connection. Docker documents the available
[container controls](https://docs.docker.com/engine/containers/run/).

Keep publication in a separate trusted process. It receives immutable reviewed
artifacts, verifies current ownership and check evidence, and performs only the
configured target's permitted GitHub writes. It does not run target build
scripts, Git hooks or model instructions. Agents and target code never receive
its GitHub credentials.

Verify the first end-to-end run against a disposable fixture repository, with
real Git changes and subprocess regression checks. Label deterministic agent
outputs and simulated GitHub publication. Live execution additionally requires
a separately selected target, real adapters, provisioned credentials and verified
isolation. DevLoop itself is never an implicit target.

This changes service and deployment boundaries. The runner needs a protected
service account, narrow provisioning, lifecycle management and explicit access to
the job queue. Implementation and deployment instructions must cover cleanup,
restart reconciliation and isolation probes before activation. Container
configuration is a mechanism to verify, not evidence that isolation already works.

Alternatives are orchestration and the graph with target execution deferred, or
a broker on a dedicated remote SSH host. The remote option adds pinned host-key
verification, scoped credentials, host provisioning and reconnection handling.
Running target code inside web/worker containers or giving agent containers the
Docker socket does not satisfy the existing boundary.

## Concurrency and recovery

- PostgreSQL remains the source of truth for objectives, tasks, dependencies,
  attempts, lease generations, events and budgets. Additive migrations preserve
  workspace records and existing idempotency receipts.
- Claim transactions lock capacity and eligible work together. Global and
  project limits apply across workers. PostgreSQL's
  [locking clauses](https://www.postgresql.org/docs/17/sql-select.html#SQL-FOR-UPDATE-SHARE)
  support queue consumers, but skipping locked rows alone does not enforce a
  global capacity limit.
- A claim creates an attempt and lease generation. Heartbeats renew only the
  current generation. State writes and external operations check ownership;
  expired workers cannot submit accepted results.
- Lease loss does not prove a subprocess stopped. Reconciliation must terminate
  or account for an old job before releasing its execution capacity or starting
  a replacement. Container identity includes the attempt generation.
- Parallel branches have separate checkouts. Integration uses verified artifacts
  against a recorded base SHA and serializes per target. Conflicts block or
  request another bounded iteration; they are never silently overwritten.
- Pause stops new claims while active work settles. Cancellation becomes final
  only after job termination is reconciled. Retry attempts and review iterations
  are distinct, both bounded by the run's deadline and budget.
- Stable operation identifiers and recorded publication intent support remote
  reconciliation. After an ambiguous GitHub result, inspect existing objects
  before retrying. A database lease alone cannot promise exactly-once remote writes.

## Live graph

Reuse the sidebar and typography with a larger bounded canvas for the selected
project. Use local SVG, readable node controls and restrained state colors.
Parallel task lanes, connecting edges and an iteration timeline explain the flow.
Active motion represents persisted work and respects reduced-motion preferences.

Selecting a node exposes its role, state, attempts, timestamps, review findings
and check evidence. Support fit-to-view, zoom, keyboard selection and a readable
list alternative on narrow screens. Contain the graph at 320px and show a real
empty state before the first run.

Use a versioned snapshot/event API with durable ordering and resumable updates.
Reconnect refreshes authoritative state before displaying newer events. A
disconnected browser reports stale status; animation must not invent progress.
Preserve selection and focus during updates. No browser storage holds business
state. Pause, resume, cancel and retry appear only when their server operations
are implemented and permitted.

## Prepared contracts and remaining work

The issue branch contains `agents/contracts.py` and `agents/prompts.py` for
planner, developer, reviewer and user-evaluation roles. Outputs are bounded and
validated; plans reject duplicate, missing and cyclic dependencies. Developer
reports use relative checkout paths. Extra policy or execution fields are
rejected. These are role contracts, not connected or running agents.

The scheduler, database migration, runner, provider/publisher adapters, live graph
and operational controls have not been implemented. Record the operator's
architecture selection in issue #5 before implementing the new boundary, then
add an accepted ADR and update the guides with the verified implementation.

Verification covers competing claims, capacity limits, stale owners, dependency
ordering, cancellation, killed workers, restarted runners, failed checks,
exhausted budgets and ambiguous publication. Use disposable synthetic data.
Browser verification covers updates, reconnects, keyboard interaction and
screenshots at 320px, 768px and desktop. Required checks, CI, review, merge and
deployment remain part of the complete delivery.
