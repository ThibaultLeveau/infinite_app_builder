# Roadmap

## Milestone 0 — foundation (delivered)

- Repository, issue/PR delivery workflow, adapted agent instructions.
- Locked Python package and separate web/worker entry points.
- Read-only responsive overview, health/status API, PostgreSQL migration baseline.
- Local Compose, VPS overlay, CI, backup/deployment guidance.
- Browsable usage/technical guides, architecture decision, original brief, handoff.

There is no autonomous behavior or target application yet.

## Milestone 1 — one objective to one tested draft PR (next)

Use the [preserved requirements](reference/milestone-1-brief.md) when this milestone
is explicitly requested. Deliver one vertical slice with:

- Objective priority and success criterion; persisted run log; pause/resume.
- One validated planner task per objective and one developer worker.
- Transactional claims/leases, stable identities, bounded retries and run budgets.
- Disposable isolated target workspace, real Git changes, time-limited checks.
- A credential-free deterministic demo with an explicitly simulated publisher.
- Separate live Codex/GitHub App adapters and a trusted publisher boundary.
- Crash recovery that reconciles issues/branches/PRs before retrying remote writes.
- Updated guides describing only actual implemented labels, states, and commands.

Acceptance includes a second objective arriving during a run, priority re-evaluation
at the next claim, failure blocking a PR, pause/resume, run limits, and restart
following issue/PR publication but before local recording. Objective completion
remains a separate decision. The sample task must first fail its regression check
and then pass it; a simulated link alone is not evidence of a working demo.

## Subsequent milestones (planned)

| Area | Intended outcome |
| --- | --- |
| Feature inventory | Persistent map of implemented capabilities and constraints to ground planning |
| User agents | Named Playwright journeys on preview deployments; evidence and deduplicated findings |
| Preview lifecycle | Per-PR deployment URLs, health checks, bounded lifetime, teardown |
| Parallel developers | Multiple independently leased tasks with worktree/resource isolation and budgets |
| Merge/release policy | Explicit eligibility rules, required tests/review, protected merge, verified deploy and rollback |
| Objective lifecycle | Explicit completion decisions, progress evidence, reprioritization, archive/reopen |
| Wake/idle loop | Repository events and scheduled QA wake eligible work; no unbounded idle model calls |

No background automation, release merger, external integration, or product data
model is authorized solely by appearing in this roadmap.
