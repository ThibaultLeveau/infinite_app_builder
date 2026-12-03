# ADR 007: objective-driven continuous application development

- Date: 2026-12-03
- Status: architecture accepted; implementation and live verification in progress
- Tracking: [issue #16](https://github.com/ThibaultLeveau/infinite_app_builder/issues/16)

## Approval and target

Thibault explicitly answered **“J’approuve cette architecture”** to recurring
bounded cycles until paused, Codex through the existing connector, isolated tests,
publication/merge through the trusted publisher after checks, and SSH deployment
using a fixed verified recipe. This extends ADRs 003–006 without rewriting them.

He selected **Beauf Land**, repository `ThibaultLeveau/beauf_land`, and described
the objective: a browser game in which the player controls a man mowing his garden.
The repository was empty when selected. The approved public origin is
`https://beauf.thibault-leveau.com`; the selected SSH folder is
`/home/deploy/projects/beauf_land`. The existing project has no verified source snapshot.
Use the connected SSH server only through an explicit project deployment
configuration. Never substitute DevLoop or the unrelated repository currently
selected in the global GitHub connection check.

## Decision

Retain FastAPI/Jinja, PostgreSQL, the worker, trusted host runner, connector and
publisher. The worker schedules durable cycles; the runner executes bounded
target checks in disposable containers. The connector owns bounded structured
Codex inference with tools disabled and fixed SSH release operations. GitHub
credentials stay exclusive to the publisher. No agent or target code receives
credentials, host home or a Docker socket.

Each cycle pins its objective/template, target identity, connection generations,
base revision, limits and release configuration. Orchestration and analysis select
a justified feature or fix against the objective. The publisher creates the real
issue and branch; development produces bounded text changes. Isolated checks and
review must pass before publishing a PR. Deterministic policy checks its exact head,
external check state and repository protections before merge. A failed or
uncertain stage cannot silently advance. Record deployment revision and readiness
before scheduling another cycle.

The requested first target is a browser game, so the first release recipe is a
static HTML/CSS/JavaScript application. It needs no target build framework or
server-side target execution. Tests and browser journeys run only in isolated
jobs. SSH transfers validated regular files into immutable release directories;
a fixed trusted static server serves only the selected release on loopback. An
operator-provisioned Unix socket can connect the existing containerized proxy
without exposing a host port or changing its mounts.
Keep the previous release for recovery. Public routing is configured explicitly
for the selected domain; agents cannot edit the proxy or select shell commands.
Other target stacks require a concrete recipe rather than speculative adapters.

An empty target may be initialized by the publisher with a fixed minimal README
base, making issue-linked feature branches and PRs possible. This is limited to
an explicitly selected empty repository; subsequent changes use PRs. Models may
not edit workflow files, deployment recipes, credentials or authorization policy.

Continuous means bounded cycles that repeat until paused, not one unbounded
invocation. Serialize target changes, account for model usage, fence stale owners,
preserve leases until execution cleanup is confirmed, back off when idle, and
require attention after an ambiguous publication or failed release. Start and
resume are explicit operator actions; saving a template never starts work.

## Alternatives and consequences

Templates alone do not satisfy the requested autonomous loop. GitHub Actions-only
execution would introduce a different execution/deployment and secret lifecycle.
The accepted extension reuses existing services but adds cycle/release data,
provider usage and crash recovery responsibilities. Static delivery matches the
selected empty browser-game target without running target code on the SSH host.
Private repository source and objective context are sent to the connected Codex
account; usage must be visible and bounded. PostgreSQL backups must include cycle
evidence. Readiness and live end-to-end verification remain required before
claiming completion; this decision alone is not evidence that the engine works.


## Verification record — 2026-12-03

The approved engine completed Beauf Land's first real issue-to-HTTPS release
(target issue #1, PR #2, merge `9c8ba67a2bb39fecd8c67dcd2e0dab955dfea63f`), then
started the next bounded cycle automatically. The game is available at the approved
origin. Node checks, generic browser journeys and additional isolated full-game
journeys passed. Issue #16 retains exact revisions, limits, subsequent cycle
outcomes and deployment evidence. This supplements the original acceptance record;
it does not change the decision or imply unrestricted target execution.
