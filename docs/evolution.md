# Roadmap

Each delivery is a complete, verified slice. Planned capabilities stay visibly
separate from behavior that works today.

## Foundation — delivered

Repository and issue/PR workflow; Python/FastAPI/Jinja/PostgreSQL stack; Alembic,
health/readiness, separate inert worker, CI, packaging and VPS deployment.
[ADR 001](decisions/001-foundation.md) preserves the original decision.

## Workspace — current delivery

- Codex-inspired project workspace and matching searchable documentation.
- Design rules in `AGENTS.md` and the [design system](design.md).
- Persistent projects, one level of project folders, saved chats/messages.
- GitHub, Codex and remote SSH profiles using credential references.
- Project loop instructions, cadence and bounds; configuration only.
- Verified operator writes, CSRF, versioned API, atomic idempotency and stale-save protection.

[ADR 002](decisions/002-workspace.md) records the operator’s approval and deliberate
execution deferral. No agents, providers or scheduled loops run in this release.

## Execution — proposed next

First agree on the concrete isolated execution and credential boundaries. Then
implement a bounded vertical slice with persisted run state, leases, validated
agent outputs, cancellation, budgets and crash recovery. Select a separate target
explicitly; never use DevLoop or another personal project implicitly.

The [original milestone brief](reference/milestone-1-brief.md) describes the larger
objective-to-tested-draft-PR flow. Its deterministic demo must produce real Git
changes and passing regression evidence while clearly marking simulated GitHub
objects. Real Codex/GitHub/SSH adapters require separate validation and trusted
publication. Existing saved settings must not enable execution automatically.

## Later possibilities

| Area | Intended outcome |
| --- | --- |
| Feature inventory | Persistent map of actual capabilities and constraints |
| User agents | Browser journeys with evidence and deduplicated findings |
| Preview lifecycle | Verified per-PR environments with bounded lifetime and teardown |
| Parallel developers | Leased tasks with resource and credential isolation |
| Release policy | Required checks/review, protected merge, verified deploy and rollback |
| Objective lifecycle | Explicit completion, progress evidence, reprioritization and archive |
| Wake/idle loop | Repository events and scheduled QA without unbounded idle model calls |

A roadmap entry is not architectural approval or permission for live side effects.
