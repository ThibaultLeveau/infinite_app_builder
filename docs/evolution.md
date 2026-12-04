# Roadmap

Each delivery is a complete, verified slice. Planned capabilities stay visibly
separate from behavior that works today.

## Foundation — delivered

Repository and issue/PR workflow; Python/FastAPI/Jinja/PostgreSQL stack; Alembic,
health/readiness, separate inert worker, CI, packaging and VPS deployment.
[ADR 001](decisions/001-foundation.md) preserves the original decision.

## Workspace — delivered

- Codex-inspired project workspace and matching searchable documentation.
- Design rules in `AGENTS.md` and the [design system](design.md).
- Persistent projects, one level of project folders, saved chats/messages.
- GitHub, Codex and remote SSH profiles using credential references.
- Project loop instructions, cadence and bounds; configuration only.
- Verified operator writes, CSRF, versioned API, atomic idempotency and stale-save protection.

[ADR 002](decisions/002-workspace.md) records the operator’s approval and deliberate
execution deferral in that release.

## Fixture execution — delivered

Thibault approved the host runner and separate publisher with a disposable fixture
first in [ADR 003](decisions/003-agent-workflows.md). Delivered: deterministic role
contracts, two parallel changes, real isolated Git/subprocess checks, bounded
revision loops, global/project capacity, leases, cancellation, budgets, crash
reconciliation and a live SVG graph with inspectable evidence. Publication is
simulated. The worker is now active; saved preferences never start work implicitly.

The [original milestone brief](reference/milestone-1-brief.md) describes the larger
objective-to-tested-draft-PR flow. Its deterministic demo must produce real Git
changes and passing regression evidence while clearly marking simulated GitHub
objects. That fixture slice is now implemented. Real provider connections are now delivered as a separate setup slice below.
The static development contract is now defined in ADR 007 below. Existing saved settings must not enable execution automatically.


## Real connection onboarding — delivered

[ADR 004](decisions/004-real-connections.md) records approval for a dedicated
connection service and protected credential storage. Guided setup provides
read-only GitHub App access and repository discovery, Codex device sign-in/model
response checks, and dedicated-key SSH identity/workspace checks. Durable jobs,
expiry, cancellation, retry and disconnection are included. No live coding runs
or draft publication were requested for this delivery.

## Reviewed GitHub publishing — delivered

[ADR 005](decisions/005-github-publishing.md) records Thibault's expanded scope and
explicit approval. The existing trusted publisher owns separate GitHub credentials
and creates operator-reviewed issues or commits on new branches with draft PRs.
The wizard requests write permissions; durable checkpoints and explicit
reconciliation handle ambiguous responses. Autonomous coding and releases remain
separate. The required webhook URL is included in the manifest even with delivery
disabled, and rejected registrations can be restarted.

## Project source selection — delivered

New projects require connected GitHub and SSH profiles. The form browses remote
folders, filters accessible repositories dynamically and creates an empty repository
from its name and visibility when requested. Verified source identity is stored
per project; no checkout or target execution starts. Existing project data and
credentials remain in place. [ADR 006](decisions/006-project-sources.md) records the
scope and existing-boundary implementation.

## Workflow templates and continuous development — delivered

Five [versioned templates](workflow-templates.md) describe continuous improvement,
feature delivery, bug repair, quality/tests and performance. Each can be selected
and saved with an application objective. The continuous recipe includes issue,
branch, development, tests, PR, protected merge, server deployment and repetition.
The worker schedules bounded durable cycles through Codex, isolated static checks,
GitHub release gates and a fixed SSH recipe. [ADR 007](decisions/007-continuous-development.md)
records approval and Beauf Land as the selected target. Issue #16 records actual
checks, deployment and real end-to-end verification. The first Beauf Land issue,
PR, protected merge and HTTPS release completed through the engine; another cycle
started automatically. The live game supports keyboard/touch mowing, completion
and replay. Review context preserves changes against the original pinned base;
feature-specific checks run within the existing isolated test recipe.

## Parallel developers and operator decisions — delivered

[ADR 008](decisions/008-parallel-decisions.md) records bounded batches of up to
five concurrent developers within one pinned static cycle, combined verification
and serialized publication. Successful cycles can restart without a cooldown.
Project conversations save versioned operator decisions by default, with a note
opt-out; PostgreSQL owns the history and generates the target `DECISIONS.md`.
New decisions take priority over analysis and fence obsolete unpublished work.
[Issue #23](https://github.com/ThibaultLeveau/infinite_app_builder/issues/23) and
[next steps](next-steps.md) record real execution and target verification.

Beauf Land's third-person 3D release completed through this workflow in cycle 10:
[target PR #12](https://github.com/ThibaultLeveau/beauf_land/pull/12), merged revision
`e35def3b2cd80a028b9eaffdbd051c608129ab9f`, and verified public HTTPS content.
Fifty behavioral tests, browser journeys at 320/768/1440 and six inspected
captures covered the shaded garden, following camera, visible gardener/mower,
cut grass and real controls. All 15 public files matched the tested candidate,
including the generated operator decisions. Five real developer turns ran
concurrently during implementation, and four during the framing correction.
An explicit **Continue saved candidate** operation preserves unpublished work
after exhausted bounds, while retaining historical usage and requiring a fresh
matching source snapshot, checks and review before release.

## Project changelogs and proactive feature selection — delivered

Each project overview shows its latest three verified releases, with paginated
history, user-facing notes and application/PR links. Notes are checked during
review and become visible only after a matching verified deployment. Historical
deliveries remain accessible with an honest fallback, without importing external
or simulated releases. New cycles receive the last ten verified deliveries even
after many unsuccessful attempts. Continuous role briefs compare feature ideas,
prioritize complete discoverable experiences and require the actual user journey
to be verified. Existing operator priorities, focused recipes, budgets and release
policy remain in force. [Issue #35](https://github.com/ThibaultLeveau/infinite_app_builder/issues/35)
records validation and deployment.

## Token usage without local caps — delivered

Issue #48 removes cycle/per-call token caps and parallel reservations while
retaining reported usage and all remaining execution and release gates. Existing
saved token limits are ignored; historical stops require explicit recovery.

## Broad autonomous outcomes and required project guidance — delivered

Issue #46 caps effective Codex parallelism at three, favors cohesive end-to-end
assignments, and makes a missing project architecture plan and root `AGENTS.md` a
first priority in each new cycle. Existing plans and scoped instructions reach all
roles. Deterministic checks prevent missing guides from reaching publication;
model review checks technology/file structure and architectural compliance.
Existing assignments drain under the cap, preserving evidence and release gates.

## Feature delivery and optional cycle budgets — delivered

Issue #52 adds per-project unlimited cycles with retained usage and explicit
pause/stop/recovery, longer isolated verification watchdogs, and structured
feature selection before issue creation. No target is implemented manually by
this platform change. Migration 0010 preserves saved candidates and historical
limits. Defaults and fixture execution remain bounded.

## Later possibilities

| Area | Intended outcome |
| --- | --- |
| Feature inventory | Persistent map of actual capabilities and constraints |
| User agents | Browser journeys with evidence and deduplicated findings |
| Preview lifecycle | Verified per-PR environments with bounded lifetime and teardown |
| More parallel target workflows | Extend beyond the bounded static-cycle developer batches tracked in issue #23 |
| More target stacks | Additional explicitly approved build/deployment recipes beyond static applications |
| Objective lifecycle | Explicit completion, progress evidence, reprioritization and archive |
| Wake/idle loop | Repository events and scheduled QA without unbounded idle model calls |

A roadmap entry is not architectural approval or permission for live side effects.
