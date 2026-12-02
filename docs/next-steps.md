# Next prompt

## Where this session leaves the project

- Repository: <https://github.com/ThibaultLeveau/infinite_app_builder>
- Workspace on the VPS: `/home/deploy/projects/dev.thibault-leveau.com`
- Site: <https://dev.thibault-leveau.com> (existing development credentials)
- Docs: <https://dev.thibault-leveau.com/documentation/>
- Phase: **milestone 0 / foundation**, tracked by
  [issue #1](https://github.com/ThibaultLeveau/infinite_app_builder/issues/1).

Read the root `AGENTS.md`, `README.md`, [architecture](architecture.md),
[technical guide](technical.md), [roadmap](evolution.md), and
[ADR 001](decisions/001-foundation.md) before edits. The issue/PR evidence is the
source for the delivered revision and checks; do not hardcode a self-referential
final commit into these docs. On the VPS `.deployment/current-revision` and the
running API/image label identify the deployed revision.

## What already works

A clean checkout can start web, PostgreSQL, migration, and an idle worker with
`docker compose up --build -d --wait`. The responsive overview links to built
MkDocs guides. Read-only API, liveness, schema-aware readiness, checks, packaging,
CI, and deployment tooling are in place. The database contains only Alembic state.
Package placeholders describe ownership but implement no agent workflow.

## What does not exist yet

Objectives, task/run models, planner/developer prompts, scheduling/leases,
pause/resume, target fixture, isolated execution, Codex adapter, GitHub App adapter,
trusted publisher, simulated PRs, run limits, crash reconciliation, and browser
journey tests are all future work. Live mode is rejected. No target repository or
integration credentials have been selected or installed. Do not infer completion
from the existence of package directories or from the name “demo”.

## Suggested continuation prompt

> Read AGENTS.md, README.md, docs/next-steps.md, docs/architecture.md, and the accepted
> decisions. Implement milestone 1 from docs/reference/milestone-1-brief.md on the
> existing DevLoop foundation. Keep this platform repository separate from the
> target fixture/application. Follow the issue/branch/check/review/merge/deploy
> workflow. Begin with the credential-free deterministic demo and one objective to
> one tested, explicitly simulated draft PR. Deliver the required persistence,
> leases, bounded retries, crash reconciliation, and isolation tests. Propose the
> concrete operator-write authentication and target-execution isolation designs
> before implementing any new trust boundary. Implement live adapters separately;
> do not enable live writes without an explicitly configured target and credentials.
> Update both guides against actual implemented UI, configuration, and behavior,
> and report any live steps that could not be verified.

For a smaller next iteration, request only persisted objectives plus their API and
UI, keeping the worker inert and revising the next-step guide afterward.

## Decisions to make during milestone 1

1. Concrete target-execution isolation and trusted publisher process/credential
   boundary. Docker access in the maintainer's terminal does not authorize mounting
   its socket into the application or target processes.
2. Operator access/CSRF design before exposing state-changing routes behind the
   existing development gate.
3. Stable task identity, database constraints/state transitions, lease duration,
   retry/cost budgets, and remote-write reconciliation contracts.
4. Live target repository and GitHub App installation, only when live execution is
   requested; the local fixture/demo needs neither.

The [original brief](reference/milestone-1-brief.md) contains the detailed acceptance
criteria and future usage-guide requirements. It is reference material, not a
standing instruction to execute every milestone on each prompt.
