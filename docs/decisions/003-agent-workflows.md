# ADR 003: concurrent fixture workflows and isolated runner

- Date: 2026-12-02
- Status: accepted by Thibault in the request conversation
- Tracking: [issue #5](https://github.com/ThibaultLeveau/infinite_app_builder/issues/5)

## Approval

The operator requested agents, workflows, concurrency and a live iteration graph.
After reviewing the execution proposal, Thibault replied **“Yes please go ahead”**
to the explicit question approving an isolated runner, separate trusted publisher
and disposable fixture first. This extends ADRs 001 and 002 without rewriting them.

## Decision

Keep FastAPI/Jinja, local JavaScript/SVG, PostgreSQL, SQLAlchemy and Alembic.
The worker maintains deadlines and recovery while runner/publisher consumers
claim persisted work under shared scheduling policy. A trusted host runner broker owns
container-engine access; no web, worker, publisher or job container receives its
socket. Jobs run without a network or host mounts, with an unprivileged user,
read-only root, bounded scratch storage, CPU, memory, processes, output and time.
The host broker receives only database configuration, never operator or publisher
credentials. A separate publisher process reconciles simulated draft records.

The first execution target is the bundled synthetic task application. Planner,
developer, reviewer and user-journey roles are deterministic and labeled as such;
Git changes and subprocess checks are real. No live target was selected, so live
mode and real Codex/GitHub/SSH integrations remain disabled. Saved chat messages
are still saved messages; fixture workflows do not create pretend assistant replies.

PostgreSQL owns runs, graph nodes, attempts, leases, capacity, events, artifacts
and simulated publication. Claims lock shared capacity and count all occupied
attempts, including expired jobs awaiting termination. Lease generations fence
results. A replacement waits for confirmed container cleanup. Review iterations
and infrastructure retries are separately bounded. Explicit start queues a run;
saving existing loop preferences never activates work.

The host service uses the database's loopback-only published port and a protected
environment file. Deployment updates its immutable runner image and restarts the
lingering systemd user service under the deploy account after migrations. This
account and its Docker privileges are trusted; target code never runs in it.
The existing public authentication and private app
network stay in place. The graph polls authenticated versioned snapshots and
ordered events; it displays disconnection, queueing and unavailable runner states.

## Alternatives and consequences

Orchestration without execution would not verify the requested loops. A remote
SSH broker would add host provisioning and key verification before a target host
has been chosen. A frontend framework or Redis queue is unnecessary. Running
target code in web/worker containers would expose database access.

The host broker is trusted infrastructure with container-engine privileges; it
must never execute task code itself or accept model-selected engine arguments.
Fixture artifacts and run history now need backups alongside workspace data.
Real providers, target selection and publication credentials need verified
configuration before any future live activation. Automatic target merge/deploy
is outside this fixture delivery.

## Deployment verification correction (2026-12-02)

The first rollout's heartbeat gate found that Docker did not publish the requested
loopback port for the internal database network. Host access to the existing
private bridge address was verified. The follow-up in issue #5 resolves that
address at deployment and publishes no database host port. This corrects the
connection detail above without adding a network/service or changing the approved
host-broker trust boundary. The original decision text remains preserved.

The broker is installed as a non-editable, per-revision package with matching
migration metadata. Its user service runs that release in Python isolated mode,
so edits or future branches in the shared checkout cannot change production
imports after a restart. This is release packaging within the approved service.
