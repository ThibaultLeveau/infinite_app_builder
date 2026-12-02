# Architecture

## Scope and stack

DevLoop is a single-operator platform in its own repository. The intended target
is a separately configured GitHub repository. The initial request authorizes
setup and documentation only. [ADR 001](decisions/001-foundation.md) records the
adopted Python/FastAPI/Jinja2/PostgreSQL stack and this scope boundary.

```text
Browser (existing HTTPS/password gate on the VPS)
  -> Caddy -> web:8000
                -> Jinja2 template + static assets
                -> /documentation/ (built MkDocs)
                -> status/liveness
                -> PostgreSQL readiness and schema check

migrate (one-shot Alembic) -> PostgreSQL
worker (separate process) -> readiness checks only; no scheduling
```

The foundation has no product state machine. Only PostgreSQL's migration version
persists. Reserved modules provide clear locations for the next implementation
without introducing speculative models or adapter code.

## Intended dependency boundaries

```text
web -> workflow -> storage
          |          |
          v          v
        agents    settings
          |
          v
    integrations / execution

worker -> workflow (future); storage readiness (today)
```

`web` translates HTTP requests and responses. `workflow` will own deterministic
business transitions and scheduling; it must not import web frameworks or
request objects. `agents` defines role-specific validated inputs/outputs;
`integrations` contains external system adapters; `execution` contains workspace
and process boundaries. Shared configuration belongs in `settings.py` and
transactions/models in `storage`. Migrations stay in one global Alembic chain.

The prospective arrows describe module responsibilities, not implemented calls.
Today only the web/worker-to-storage readiness paths run.

## Runtime and trust boundaries

Local Compose uses a standard bridge and exposes web/database on loopback. Docker
published ports require that non-internal local bridge. On the VPS the production overlay
removes host ports, attaches only web to `multisite_proxy` as `devloop-web`, and
keeps the database/worker on a private internal network. The existing Caddy service
owns DNS-facing HTTPS and the shared development password gate. Its established
legacy subpaths retain their routing. The application runs unprivileged with a
read-only filesystem, a small temporary directory, dropped capabilities, and no
host home, Docker socket, source checkout, or credential mounts.

This limits the foundation's exposure. It is **not** an implemented sandbox for
untrusted target code. Milestone 1 needs an explicit execution design and tests
that target processes cannot reach host home, publisher credentials, or the
Docker socket. A disposable Git checkout alone does not satisfy this requirement.
The worker must never gain publisher credentials merely because a future target
needs to run tests.

The current domain gate allows a read-only shell. Before accepting objectives or
settings, deliver operator authorization and CSRF protection for state-changing
HTTP routes. Preserve authenticated access on every public path, including API
and documentation. Do not enable live mode until adapters, isolation, credentials,
permissions, and explicit target selection are implemented and verified.

## Evolution rules

Reuse these boundaries. New storage, frameworks, services, authentication models,
or changes to trust/deployment boundaries require an approved ADR as described in
`AGENTS.md` at the repository root. Work inside the existing boundary does not
require repeated approval. Roadmap ideas remain proposals until requested.
