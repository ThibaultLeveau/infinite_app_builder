# Deployment

## Topology and scope

- GitHub repository: `ThibaultLeveau/infinite_app_builder`.
- VPS checkout: `/home/deploy/projects/dev.thibault-leveau.com`.
- Compose project: `devloop` using `compose.yaml` + `compose.production.yaml`.
- Web upstream: `devloop-web:8000` on existing external network `multisite_proxy`.
- Database/worker: private `devloop_database` network; no host ports.
- Persistent volume: `devloop_postgres_data`.
- Shared proxy container: `multisite-platform-caddy-1`.
- Shared proxy directory: `/srv/apps/platform/caddy` mounted at `/etc/caddy`.
- Domain: `dev.thibault-leveau.com`; existing DNS, TLS, Basic authentication, and
  no-index/no-store headers stay in place.

The root and fallback routes go to DevLoop. Preserve all existing specific
`/admin/`, `/sport/`, `/task/`, and `/patrimoine/` routes and every other domain.
Do not operate another project's services or remove its volumes. Workspace
containers contain no GitHub/Codex/SSH credentials and perform no task execution.

## One-time environment setup

Create a protected `.env.production` from `.env.production.example`. Generate a
unique URL-safe database password and put the same value in
`DEVLOOP_POSTGRES_PASSWORD` and the password part of `DEVLOOP_DATABASE_URL`. Never
paste the completed file into logs, an issue, or a PR. A safe local creation
command, which prints no secret, is:

```bash
python3 - <<'PY'
import os
import secrets
password = secrets.token_hex(32)
fd = os.open('.env.production', os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(fd, 'w') as stream:
    stream.write(f'DEVLOOP_POSTGRES_PASSWORD={password}\n')
    stream.write(f'DEVLOOP_DATABASE_URL=postgresql+psycopg://devloop:{password}@db:5432/devloop\n')
PY
```

This intentionally refuses to overwrite an existing file. Docker Compose v2.24.4+
is required for the overlay's `!reset` port removal. The existing shared proxy
network must be present. No DNS or certificate changes are required on this VPS.

## Workspace access upgrade

Before the first workspace release, provision three distinct random secrets and
the private Caddy assertion snippet. Keep `.env.production` at mode 600. Back up
that file in a protected operator location before changing it; never include it
in Git or logs. From the reviewed, merged checkout:

```bash
python3 scripts/provision-operator-access.py --proxy-dir /srv/apps/platform/caddy
```

The command preserves database credentials, generates missing operator/CSRF/API
secrets, and writes `devloop-operator.caddy` with mode 600. It prints no values and
is safe to rerun when settings match. It refuses to overwrite a different existing
assertion; rotation must be coordinated. Back up the existing `devloop.caddy` in a
protected infrastructure subdirectory, install the tracked replacement, validate
the complete Caddy configuration, and reload as described below. Keep the shared
`Caddyfile`, its Basic-auth block, and unrelated routes unchanged.

The replacement upstream strips Basic credentials and overwrites operator headers
using the authenticated user and private assertion. Install this before starting
the new web image; the old read-only image ignores the extra headers. Only web
receives these secrets. Do not mount the proxy config, host home or Docker socket
into application containers.

For rotation, create distinct new random values using protected input, atomically
update the private assertion and web environment, validate/reload Caddy, recreate
web, and verify authenticated access. Rotate API tokens separately from the proxy
secret. Rotating the CSRF signing key invalidates open forms; users reload before
saving. Do not print or paste secrets during diagnosis.

## Normal delivery

After the issue, implementation branch, passing checks, review, CI, and PR merge:

```bash
git switch main
git pull --ff-only origin main
make deploy
```

The script rejects a dirty tree, another branch, a local `main` not matching
`origin/main`, or an improperly protected environment file. Fetch/pull first so
`origin/main` is current. CI approval is checked by the maintainer before invoking
the script; the script does not query GitHub CI itself.

It builds `local/devloop:<full SHA>` with the same OCI revision label, backs up an
existing database before migrations, stops only DevLoop web/worker, applies
migrations, starts the services, and checks database/schema and worker readiness.
The initial deployment has no database to back up. Later backups go under ignored
`.deployment/backups/`; the previous image is recorded in
`.deployment/previous-image`. A migration failure leaves web/worker stopped rather
than serving incompatible code. Never use `docker compose down --volumes` for a
hosted deployment.

After a successful deployment, `.deployment/current-image` and
`.deployment/current-revision` record the running release. Compose commands after
that point use:

```bash
export DEVLOOP_IMAGE=$(cat .deployment/current-image)
docker compose --env-file .env.production -f compose.yaml -f compose.production.yaml ps -a
docker compose --env-file .env.production -f compose.yaml -f compose.production.yaml logs --tail=50 web worker
```

## One-time proxy connection

The tracked `deploy/devloop.caddy` is an upstream snippet, not a standalone site.
Install it as `/srv/apps/platform/caddy/devloop.caddy`. Back up the shared
`Caddyfile` in its protected infrastructure directory (never in this repository)
and record its hash before making the narrowly scoped change. Within
its existing `dev.thibault-leveau.com` authenticated `route`, preserve the
`basic_auth` block, redirects, and every specific legacy handler. Replace only the
old root placeholder and final 404 fallback with:

```caddyfile
handle {
    import devloop.caddy
}
```

The snippet strips the Basic `Authorization` header and overwrites the operator
identity/assertion before forwarding. It imports the private
`devloop-operator.caddy` provisioned above. Do not
copy proxy credentials into this repository, remove the gate, or reorder it after
handlers. Validate the entire shared configuration, then reload (not restart):

```bash
docker exec multisite-platform-caddy-1 caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
docker exec multisite-platform-caddy-1 caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile
```

If validation fails, restore the backed-up files before reloading. After this one-time access upgrade, code/docs
releases use the same upstream and need no proxy edit. Review the shared diff so
other sites and routes remain unchanged.

## Verify the deployed revision

1. Confirm web/database health and the idle worker log with the Compose commands
   above. Verify `migrate` exited 0.
2. Compare the container image label and `/health/ready` revision to `git rev-parse
   HEAD`, and query Alembic:

   ```bash
   docker compose --env-file .env.production -f compose.yaml -f compose.production.yaml exec -T web alembic current
   docker compose --env-file .env.production -f compose.yaml -f compose.production.yaml exec -T web python -c 'import urllib.request; print(urllib.request.urlopen("http://127.0.0.1:8000/health/ready").read().decode())'
   ```

3. From outside, request `https://dev.thibault-leveau.com/` and representative
   `/documentation/`, `/api/v1/status`, and `/health/ready` paths. Without
   credentials each must return 401 with the existing Basic challenge; HTTP must
   redirect to HTTPS.
4. With the existing credentials, verify Workspace, project and settings pages, guides, assets,
   OpenAPI, status, and readiness in HTTPS. Use a browser or protected curl credential
   input; never put the password into shell history/process arguments. Check
   mobile width and keyboard navigation when changing the UI.
5. Record source SHA, image ID, migration revision, backup path, check results,
   and any unavailable checks in the issue. Origin/internal-network verification
   plus a public 401 proves routing/access-control components but must not be
   described as a completed signed-in public-browser check.

## Backup and restore

The database now stores projects, folders, saved messages, configuration and
idempotency receipts. All records are retained indefinitely in this release.
Treat message content and receipt snapshots as private operator data. Keep at
least 30 daily backups and the backup before each release; never delete the last
known-good copy. Copy backups to operator-managed encrypted off-host storage
before relying on the workspace for irreplaceable content. This delivery does not
configure an off-host destination or an automatic daily job; the operator owns
that schedule. Local copies alone do not survive host loss.
`make deploy` creates a custom-format `pg_dump` before each subsequent migration.
For a manual backup after setting `DEVLOOP_IMAGE` as above:

```bash
umask 077
mkdir -p .deployment/backups
docker compose --env-file .env.production -f compose.yaml -f compose.production.yaml exec -T db pg_dump -U devloop -d devloop -Fc > .deployment/backups/manual.dump
```

Check the archive with `pg_restore --list` inside the database container. Test a
restore into a new disposable database first. Restore production only as an
explicit recovery operation after stopping web/worker, saving the current state,
and selecting a compatible image; restoring a backup can discard newer data.
For the disposable restore check, use a unique database name, create it with
`createdb`, pipe the archive through `pg_restore --no-owner --no-acl -d <name>`,
check `alembic_version` and representative projects/messages/settings counts,
then drop only that temporary database after verification. `make integration`
performs a synthetic dump/restore check in its own disposable container.

## Rollback

For a compatible schema, set `DEVLOOP_IMAGE` to the recorded previous immutable
image, then use the same production Compose arguments with
`up -d --no-build --no-deps web worker`. Verify image revision, readiness, and HTTPS
before updating `.deployment/current-image` / `current-revision` to match. Do not
run an older migration container or downgrade automatically. Incompatible schemas
need a reviewed forward fix or an explicitly approved restore from backup.
The workspace migration is additive, but the prior foundation image expects the
old migration head and will fail readiness after the upgrade. Prefer a reviewed
forward fix. Never downgrade `0002_workspace` on a live database: its downgrade
drops workspace tables and data. A restore requires explicit operator recovery
authorization and a compatible image.

For a first-deployment proxy failure, restore the saved shared Caddy files,
validate, and reload; leave unrelated routes unchanged. Stopping DevLoop does not
require removing its database volume or altering shared proxy authentication.
