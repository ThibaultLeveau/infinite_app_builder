# ADR 001: initialize the DevLoop foundation

- Date: 2026-12-02
- Status: accepted for initialization by the user's current request
- Tracking: [issue #1](https://github.com/ThibaultLeveau/infinite_app_builder/issues/1)

## Context

The user requested initialization of the empty `infinite_app_builder` repository,
agent rules equivalent to those in the LifeOS project, access through
`dev.thibault-leveau.com`, and enough documentation for a straightforward next
prompt. The attached brief describes a much larger milestone. It supplies product
direction and a preferred stack, but the explicit “for now only init everything”
limits this delivery to the foundation.

## Decision

Use DevLoop as the working name and Python 3.13, FastAPI, Jinja2, PostgreSQL 17,
SQLAlchemy/Alembic, pytest, uv, Docker Compose, and MkDocs. Preserve the brief's
package boundaries. Add HTMX when interactive forms are implemented; avoid
shipping unused client code. Use a no-op baseline migration rather than premature
objective/run tables. Keep separate web and inert worker processes.

Expose a real read-only overview and health/status routes. Accept only `demo`
configuration and reject live mode. Use the existing VPS Caddy deployment/network
and development password gate; preserve legacy subpaths. Ship documentation
inside the same image and record the source SHA in the image label and API.

Adopt the referenced issue → branch → checks → PR → explicit self/independent
review → merge → VPS deployment workflow. The empty repository needed one empty
root commit on `main` to make the first branch/PR possible; all implementation
files follow the issue-specific branch workflow.

## Alternatives

A full milestone 1 implementation would overrun the current request. A static
placeholder alone would leave the Python/database/deployment setup unresolved.
A frontend framework or alternate hosting service would diverge from the supplied
brief and existing infrastructure without benefit for this foundation.

## Consequences

The next prompt can implement a vertical slice on an installed and deployed
foundation. There is no implemented objective-to-PR flow, fake demo result,
execution sandbox, target repository, Codex integration, or GitHub publisher.
Authentication for future writes and target-execution isolation still need
concrete designs and validation. The read-only development gate is preserved;
no credentials are stored in the repository. No new hosting service is created.
