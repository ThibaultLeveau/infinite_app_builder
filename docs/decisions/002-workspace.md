# ADR 002: persistent workspace and operator access

- Date: 2026-12-02
- Status: accepted by Thibault in the request conversation
- Tracking: [issue #3](https://github.com/ThibaultLeveau/infinite_app_builder/issues/3)

## Context and approval

The operator requested a Codex-inspired interface and documentation, integration
configuration for GitHub, Codex and remote SSH, projects containing folders,
chats, and project-level loop configuration. The read-only foundation could not
save this data or authorize public writes.

Thibault explicitly chose **“Workspace first: saved chats, integration profiles
and loop settings; execution follows.”** He also explicitly chose **“Approve the
proposed access and credential design.”** The proposal preserves the existing
password gate, adds a verified proxy assertion and CSRF protection, and saves
references to server-provisioned credentials rather than credential values.

This decision extends, and does not rewrite, [ADR 001](001-foundation.md).

## Decision

Keep FastAPI, Jinja, PostgreSQL, SQLAlchemy, Alembic, MkDocs and the separate inert
worker. Add projects, one level of project folders, saved chats/messages, three
integration profiles and per-project loop configuration. Folders organize chats;
they do not create filesystem directories. No provider is contacted, no credential
reference is resolved, and no agent, SSH command or loop is executed.

HTML forms and `/api/v1/` call one application service in `workflow/workspace.py`.
PostgreSQL transactions own changes and atomic idempotency receipts. Case-folded
project/folder names are unique in their scope. A composite foreign key prevents
cross-project folder membership. Version checks reject stale settings edits.
Each mutation requires a UUID request key; the receipt and result commit together.

Keep the shared Caddy Basic-auth gate. Inside its authenticated DevLoop handler,
Caddy overwrites `X-DevLoop-Operator` with the authenticated identity and
`X-DevLoop-Proxy` with a private random secret. The hosted web service requires and
checks that secret; client-provided assertions cannot replace it. The private
upstream snippet is outside Git. Existing Basic credentials are stripped before
forwarding. Other domains and legacy handlers stay intact.

Browser writes require the configured canonical Origin (or same-origin Referer),
a signed random CSRF token matching an HttpOnly, SameSite=Strict cookie, and an
idempotency key. HTTPS cookies use the `__Host-` prefix and Secure attribute.
Tokens expire after one day. A separate `X-DevLoop-Api-Key` authorizes scripts
without CSRF cookies; the public domain still requires Basic authentication.
All workspace reads also require operator access. Health, static documentation,
OpenAPI and static status remain internally readable, with the public gate intact.
The local/test environment deliberately supports loopback development without a
proxy assertion; production deployment sets `environment=development` and fails
closed if web access secrets are absent. Only web receives operator secrets.

Integration fields are validated non-secret metadata. Credential fields accept
reference names, not tokens or private keys. Profiles always report
`not_connected`; loops always report `execution_enabled=false`. No background
activation happens when a profile or schedule is saved. Enabling execution later
requires a separate decision and explicit action.

## Alternatives

A second login/session system would duplicate the existing single-operator gate
and add recovery/session lifecycle work. Trusting only the incoming username
header would let other proxy-network clients forge an identity. The shared secret
makes the assertion independently verifiable. Using the proxy secret as an API
key would couple two rotation and access scopes; the API token is separate.

Encrypted credentials entered through the UI would need an encryption-key,
rotation, backup and recovery design. Credential references avoid creating a
credential store before execution is implemented. Browser storage would not meet
the durable source-of-truth contract. A new frontend framework or hosting service
is unnecessary for these forms and would change approved architecture.

## Consequences

The operator can organize and configure real persisted workspace records now.
Saved conversations do not imply an assistant is responding. Codex-inspired
layout is a design reference, not a claim of Codex product parity. Small local
JavaScript supports navigation; normal forms work without a client framework.
HTMX remains optional until partial-page updates provide a concrete benefit.

Business data and retry receipts now require backups and retention care; see
[technical data lifecycle](../technical.md#data-lifecycle) and
[deployment](../deployment.md#backup-and-restore). The migration is additive to
the foundation. Downgrading it deletes workspace records and is never automatic.
Target isolation, provider adapters, live credentials, scheduling, leases,
publication and automatic release policy remain outside this delivery.

## Verification

HTTP tests cover authentication, separate API credentials, origin/CSRF failures,
masked errors and validation. Disposable PostgreSQL tests cover migrations,
constraints, simultaneous retries, rollback, version conflicts, HTML escaping,
and persistence across a new app instance. Browser journeys exercise the real
forms and responsive navigation. Issue #3 records actual checks, review and
production deployment evidence.
