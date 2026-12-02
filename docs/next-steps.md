# Next steps

The workspace is ready to organize work. Execution is the next explicit decision.

## Active request — issue #5

The operator has requested concurrent agents, iterative workflows and a live
graph. [Issue #5](https://github.com/ThibaultLeveau/infinite_app_builder/issues/5)
and branch `feat/5-agent-workflows` track this work. The
[execution proposal](agent-workflows.md) describes the runner/publisher boundary,
concurrency guarantees, graph and alternatives. Architecture approval and an
explicit live target are still pending; the proposed first verification target
is a disposable fixture. This proposal is not approved architecture.

The branch has validated role contracts and prompts, with focused tests. It has
no scheduler, runner, live adapters or graph yet. Nothing from this request has
been deployed. Continue the same issue and branch after the execution decision;
the delivered-state description below remains authoritative.

## Delivered state

- Repository: <https://github.com/ThibaultLeveau/infinite_app_builder>
- Workspace: `/home/deploy/projects/dev.thibault-leveau.com`
- Site: <https://dev.thibault-leveau.com>
- Guides: <https://dev.thibault-leveau.com/documentation/>
- Delivery tracking: [issue #3](https://github.com/ThibaultLeveau/infinite_app_builder/issues/3)

The current capability is **workspace configuration and saved chats**. The user
explicitly selected this scope, with real execution deferred. Projects, folders,
chats/messages, profiles and loop settings persist in PostgreSQL. All business
operations have a versioned API. Operator/CSRF protection, idempotency, version
checks, design rules and matching searchable documentation are implemented.

Read `AGENTS.md`, `README.md`, [architecture](architecture.md),
[technical guide](technical.md), and both accepted ADRs before changing the project.
Issue/PR evidence is authoritative for verification. The deployed revision is
recorded in `.deployment/current-revision`, the image label and status API.

## Still unavailable

AI responses, Codex execution, SSH connections, GitHub access/publication,
objectives/tasks/runs, scheduling, leases, budgets consumed by execution, target
isolation and automatic release policy are not implemented. Saved profiles remain
`not_connected`; loop settings remain `execution_enabled=false`. The worker is
inert. No actual provider credentials or target application were selected.

There is one organizational folder level and one global profile of each type.
Deletion/archive, nested folders, multiple SSH hosts, pagination and automated
off-host backup configuration are not implemented.

## Suggested next request

> Read the current guides and ADRs. Propose a concrete isolated execution design
> for real Codex conversations and bounded project loops. Keep this platform
> separate from its explicitly selected target application. Explain the runner,
> SSH host verification, provider credentials, publisher isolation, leases,
> cancellation, budgets and recovery. Obtain agreement for any new trust/service
> boundary before implementing it. Reuse the existing workspace access and API
> contracts; do not silently activate saved loop preferences. Deliver one verified
> vertical slice and document actual capabilities and remaining limitations.

The original [milestone brief](reference/milestone-1-brief.md) remains reference
material, not authorization to implement the entire roadmap. A credential-free,
isolated fixture is a suitable first execution slice after its architecture is
approved. A simulated provider response or PR link alone is not evidence that
real target changes and verification work.
