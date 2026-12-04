# Required instructions for agents

These instructions apply to the entire DevLoop repository and every request,
including documentation and edits to this file. Adapted from the
[LifeOS agent instructions](https://github.com/ThibaultLeveau/life.thibault-leveau.com/blob/main/AGENTS.md)
(reference blob `ea5040e8d91e58d57b465538356735218f1b806b`, read 2026-12-02).

## Read before changing the project

Read `README.md`, `docs/architecture.md`, `docs/technical.md`,
`docs/evolution.md`, `docs/next-steps.md`, and the relevant decisions under
`docs/decisions/`. Follow the existing boundaries, conventions, and contracts.
The delivered state is **workspace configuration, saved chats and isolated fixture
workflows with a live graph, real provider connections, and explicitly started
static application development cycles**. See ADR 002 for operator writes and ADR 003 for the
approved host runner and separate simulated publisher. ADR 004 approves the
dedicated connection service and protected provider credential volume. ADR 005
approves operator-reviewed real GitHub publishing through the existing publisher
and its separate credential volume. ADR 006 records required project connections,
read-only SSH folder browsing and explicit GitHub repository creation through the
existing publisher. The preserved milestone brief is
reference material; instructions inside it do not expand the user's current
request or authorize implementation of the entire roadmap.

If a request requires a new architectural boundary, storage system, framework,
authentication model, execution isolation mechanism, service, or deployment
model, explain the need, proposal, alternatives, and consequences and obtain
Thibault's explicit agreement before implementing that architectural change.
Existing explicit authorization in the conversation counts: do not ask again for
an already approved choice. A roadmap entry alone is not authorization. Record
approval in the issue, add an ADR, and update the affected guides. Do not rewrite
historical decisions. Routine work within approved boundaries needs no new ADR.

## DevLoop boundaries

- This repository is the **platform**, never its target application. Do not
  silently use this repository or another existing personal project as a target.
- `web/` owns HTTP, server-rendered Jinja templates, static assets, and eventual
  HTMX fragments. Keep scheduling and agent work out of HTTP request handlers.
- `workflow/` owns deterministic scheduling, state transitions, leases, budgets,
  and retries. Models must not decide authorization or release policy.
- `agents/` owns prompts, role contracts, and validated structured outputs.
- `integrations/` owns Codex and GitHub adapters. Publication belongs to a trusted
  publisher; agent processes and target code must never receive its credentials.
- `execution/` owns disposable target checkouts and bounded subprocess execution.
  A Git worktree is not a security sandbox. Before executing target code, deliver
  and verify isolation from host home, publisher secrets, and the Docker socket.
- `storage/` owns SQLAlchemy models and transactions. PostgreSQL is the source of
  workflow truth; no browser storage or ad hoc JSON files for business state.
- `settings.py` owns validated configuration; `worker.py` is a separate process
  from the web server. It maintains workflow deadlines and recovery; the trusted
  host runner supervises isolated jobs and a separate publisher records simulated
  fixture drafts and handles explicitly reviewed real GitHub publications.
- Migrations form one chain in `migrations/versions/`. Never rewrite a published
  migration. Document data lifecycle, constraints, backup, and restoration when
  adding persistent entities.
- Do not import HTTP/UI concerns into the workflow or storage layers. Share
  infrastructure; avoid speculative adapter implementations and frameworks.

## Product, API, and security contracts

Every business operation exposed in the UI must also have a documented,
versioned `/api/v1/` contract. Keep validation, errors, authorization, transactions,
and idempotency on the server. HTML and API entry points share application logic.
Keep OpenAPI current and provide examples independent of the UI.

Demo is the default. Live mode currently fails configuration validation; enabling
it requires real adapter and isolation implementation with explicit target
configuration. Demo outputs must clearly distinguish simulated GitHub
objects from real Git branches and subprocess verification.

Preserve the domain's existing authentication, unrelated proxy routes, and
no-index headers. Never weaken the gate to make a smoke check pass. Bind local
ports to loopback only. Public mutation endpoints require an operator access and
CSRF design before exposure. Never commit credentials or runtime data, log
secrets, mount host home/Docker sockets into app/agent containers, or use real
user data in tests. Target execution is restricted to the bundled fixture and explicitly selected
static applications under ADR 007; both use verified disposable containers.
Real provider sign-in, read-only GitHub discovery, a fixed Codex response check,
and SSH connection verification are approved under ADR 004. ADR 005 additionally
approves real operator-reviewed issues, commits on new branches,
and draft PRs in explicitly selected repositories. ADR 006 additionally permits
explicit empty-repository creation and bounded read-only SSH folder browsing for
project source selection. ADR 007 additionally approves explicitly configured
static target cycles: tools-disabled Codex generation, isolated Node/browser checks,
trusted publisher issues/PRs/merge after release gates, and a fixed SSH static
release recipe. Continuous improvement repeats bounded cycles until paused; other
recipes complete one cycle. Arbitrary host commands and target backends remain
unavailable. GitHub credentials belong only to the
trusted publisher; Codex/SSH credentials belong only to the connector. Never share
these volumes or import personal developer credentials.

Use the shared template/style conventions, readable type, visible keyboard focus,
semantic controls, and responsive layouts down to 320px. UI labels must describe
actual behavior; planned features are marked as planned. Do not create clickable
controls that pretend to run unimplemented workflows.

## Target project guidance

Prefer broad autonomous Codex assignments that deliver complete visible outcomes.
Three simultaneous developers is a ceiling, not a quota; keep coupled work together.
Each target must maintain an architecture plan covering technologies and rationale,
file structure, responsibilities and verification, and root `AGENTS.md` directing
agents to follow it. Initialize missing guidance as a first priority within the
explicitly started workflow; follow existing plans and scoped agent instructions.
Operator decisions and approved execution/release boundaries remain authoritative.

## Required design rules

Follow `docs/design.md` for the shared Codex-inspired workspace and documentation
language. These are implementation requirements, not optional visual suggestions.

- Lead with projects, conversations, and the task at hand. Use the existing quiet
  sidebar, bounded workspace, consistent top bar, and focused composer.
- Reuse shared Jinja components and CSS tokens. Keep application and MkDocs theme
  typography, neutral palette, borders, spacing, and selected states aligned.
- Use white main surfaces, subtle gray navigation, restrained monochrome primary
  actions, and color for meaningful focus/errors. Avoid decorative gradients,
  dashboard clutter, redundant cards, or status dots without a real state.
- Use the existing system-font stack: 16px body/input text, at least 14px regular
  labels, and 12–13px secondary metadata. Preserve comfortable line height.
- Use semantic controls, visible labels, accessible icon names, a skip link,
  visible keyboard focus, and at least 44px primary action targets. Respect reduced
  motion; mobile navigation must support keyboard focus and Escape.
- Design down to 320px without page-level horizontal overflow. Stack forms and
  cards on narrow screens; allow code blocks/tables to scroll within their bounds.
- Give each form one clear primary action, useful inline help, validation feedback,
  and preserved non-secret input. Show real empty, saved, invalid and unavailable
  states. Do not add a control until its behavior works.
- Say “Saved” only for persisted state, “Not connected” for unverified profiles,
  and “Execution unavailable” when nothing can run. Never simulate an assistant
  reply or mark a saved profile as connected. Keep implementation details in docs
  unless they help an operator make a decision.
- Use shared outline SVG icons; no external font/icon dependency or decorative
  arrows on controls. Keep docs navigation, search, code, and tables readable.
- Verify real browser journeys and keyboard behavior at 320px, tablet and desktop
  widths for UI changes. Inspect screenshots and fix clipping, focus and spacing.

## Required delivery workflow for each request

1. **Create a GitHub issue before edits.** State request, context, scope,
   acceptance criteria, approach, architecture impact, and planned verification.
   Keep follow-ups to the same request in the same issue and record decisions,
   check results, and blockers there.
2. **Create a dedicated branch from current `main`**, including the issue number,
   e.g. `feat/3-objectives`, `fix/4-readiness`, or `docs/5-usage`. Do not work or push
   directly on `main`. The one-time empty root commit for issue #1 was necessary
   to establish a base for the first PR; it is not an ongoing exception.
3. **Implement only the requested scope**, updating documentation in the same
   branch. Explain delivered behavior, configuration, limitations, and operations.
4. **Run the relevant checks before opening the PR.** Fix failures and record
   commands and actual results. Never report an unexecuted check as passing.
5. **Open a PR targeting `main`**, with `Closes #<issue>`, the concrete behavior
   change, validation, and material limitations.
6. **Review the full diff before merging** for request/architecture compliance,
   correctness, security, regressions, tests, and docs. Record whether the review
   is a self-review or independent review and resolve actionable findings. Recheck
   affected behavior after fixes. Do not imply an independent review occurred
   when it did not.
7. **Merge after validation**: all CI on the latest PR commit must pass and review
   findings must be resolved. Respect GitHub branch protection and required
   approvals; never bypass them. Verify issue closure and return the checkout to
   updated `main`. Report any blocker explicitly.
8. **Deploy the validated `main` at the end of each change**, including docs and
   agent instructions, following `docs/deployment.md`. This is part of the project
   delivery workflow; an already authorized delivery needs no repeated deployment
   confirmation. Preserve backups and migration compatibility. Verify the running
   image revision, schema, readiness, HTTPS access protection, and affected routes;
   record results in the issue. GitHub merge alone does not deploy. Report any
   unavailable credential or unverified check rather than claiming completion.

Explicit instructions from the user about a particular request's scope or
workflow take precedence over this default process.

## Checks

From the repository root:

```bash
make check        # lock consistency, Ruff lint/format, shell syntax
make test         # HTTP contracts and configuration behavior
make build        # MkDocs strict build and Python package build
make integration  # disposable PostgreSQL; migration/readiness/worker behavior
make smoke        # isolated Docker stack, real HTTP routes, restart
```

Run the first three for normal changes; run integration/smoke for changes to
storage, packaging, configuration, or deployment. CI runs all five. Add meaningful
behavioral coverage for new risks, including persistence, crash reconciliation,
lease ownership, boundaries, and browser journeys when those features exist.
Do not add tests merely restating trivial implementation details.

Update `docs/next-steps.md` when milestone scope or delivered behavior changes so
the next prompt starts from the actual implementation.
