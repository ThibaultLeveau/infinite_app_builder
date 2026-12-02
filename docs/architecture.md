# Architecture

DevLoop is a single-operator platform. The workspace stores projects and saved
conversations; future target execution belongs to separately selected application
repositories and is not implemented in this release.

[ADR 001](decisions/001-foundation.md) records the foundation stack.
[ADR 002](decisions/002-workspace.md) records explicit approval for persistent
workspace state, verified operator writes and credential references.

## Runtime

```text
Browser / script
  -> existing HTTPS + Basic-auth gate in Caddy
  -> verified operator assertion / separate API key
  -> web:8000
       -> HTML forms and /api/v1 contracts
       -> workflow workspace validation and application operations
       -> storage transactions -> PostgreSQL
       -> static assets and built MkDocs guides

migrate -> one global Alembic chain -> PostgreSQL
worker  -> schema-aware readiness only; no claims, scheduling or execution
```

HTML and API use the same application service. Browser writes require a matching
canonical origin and signed CSRF cookie/token. Scripts may use the separate
operator API key; the public gateway still authenticates them. Idempotency receipts
commit with each mutation. Validated inputs never directly invoke remote tools.

## Module boundaries

```text
web -> workflow -> storage -> settings
worker -> storage readiness

Reserved for future execution:
workflow -> agents -> integrations / execution
```

`web` translates HTTP and renders UI. `workflow` owns deterministic application
rules, and will own scheduling and state transitions when approved. `storage`
owns models, transactions, constraints and locks. Neither imports HTTP concerns.
`settings.py` owns validated process configuration. `docs_theme/` is presentation
for the existing MkDocs build, not a separate service.

`agents`, `integrations` and `execution` retain their reserved responsibility.
Integration *profiles* are workspace metadata; there are no provider adapters.
No model decides authorization or release policy. Future publication must remain
in a trusted publisher whose credentials never reach target code.

## Trust and deployment

Local Compose binds application/database ports to loopback. Local/test web mode
allows direct access for development and must not be exposed publicly. Production
sets `environment=development`, removes host ports, and joins only web to the
existing `multisite_proxy` network as `devloop-web`. Database and worker remain on
the private internal network.

The shared Caddy handler preserves Basic authentication and legacy subpaths.
It strips the Basic password and overwrites operator identity/assertion headers.
A protected private snippet holds the proxy secret. The hosted web service fails
configuration if its proxy/CSRF secrets are absent. A distinct API token supports
scripts. Only web receives these operator secrets, not worker or migration.

Containers remain unprivileged with read-only filesystems, dropped capabilities,
a bounded temporary directory, and no host home, Docker socket or target checkout
mounts. They contain no GitHub/Codex/SSH credentials. Non-secret credential
references are not resolved. A reference is not proof of available access.

These restrictions protect this workspace service. They do **not** implement an
isolation mechanism for running untrusted target code. SSH access or a Git worktree
alone is not a sandbox. Actual execution still needs explicit isolation, pinned
remote identity, bounded subprocesses, credential separation and tests.

## Persistent data and limits

Projects own folders and conversations. Conversations own saved user messages.
Loop settings are project-specific, while the three integration profiles are
workspace-wide. PostgreSQL enforces folder/project membership, uniqueness,
versions and numeric limits. The [technical guide](technical.md#data-lifecycle)
describes entities, retries, retention and backup obligations.

This release does not implement AI replies, objective/task/run state machines,
leases, retries of external operations, scheduling, remote execution, publication
or automatic release. Live mode remains invalid. Future implementation must not
silently activate previously saved configuration.

## Evolution rules

Reuse the established boundaries. New storage, frameworks, services,
authentication models or trust/deployment boundaries require explicit agreement
and a new ADR as specified in `AGENTS.md`. Roadmap entries alone do not authorize
implementation. Historical decisions remain unchanged.
