# Deployment

## Topology and scope

- GitHub repository: `ThibaultLeveau/infinite_app_builder`.
- VPS checkout: `/home/deploy/projects/dev.thibault-leveau.com`.
- Compose project: `devloop` using `compose.yaml` + `compose.production.yaml`.
- Web upstream: `devloop-web:8000` on existing external network `multisite_proxy`.
- Database/worker/publisher: private `devloop_database` network, with no published
  database or web host ports. The trusted host runner uses the database bridge address.
- Runner: `devloop-runner.service`, a lingering systemd user service under deploy.
- Persistent volume: `devloop_postgres_data`.
- Shared proxy container: `multisite-platform-caddy-1`.
- Shared proxy directory: `/srv/apps/platform/caddy` mounted at `/etc/caddy`.
- Domain: `dev.thibault-leveau.com`; existing DNS, TLS, Basic authentication, and
  no-index/no-store headers stay in place.

The root and fallback routes go to DevLoop. Preserve all existing specific
`/admin/`, `/sport/`, `/task/`, and `/patrimoine/` routes and every other domain.
Do not operate another project's services or remove its volumes. The connector holds only Codex/SSH credentials. The trusted publisher holds
GitHub credentials in a separate `devloop_github_credentials` volume.
Web, worker and project containers receive neither credential volume. Connector and
publisher never receive each other's store. Only the host broker has
Docker access; target execution occurs exclusively in isolated job containers.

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
is required for the overlay's port overrides. The existing shared proxy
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

It builds the application, connection-service and project-runner images with
matching OCI revision labels. The runner installs its unchanged toolchain before
applying the revision label, so later source/revision-only builds reuse that layer.
It stops only DevLoop web/worker/publisher/connector
and the host runner, backs up the database and credential volume, applies
migrations, starts the services and checks database/schema readiness plus all
four service heartbeats on the deployed revision. The broker runs its isolation probe before heartbeating.
The initial deployment has no database to back up. Later backups go under ignored
`.deployment/backups/`; the previous image is recorded in
`.deployment/previous-image`. A migration failure leaves execution and web stopped rather
than serving incompatible code. Never use `docker compose down --volumes` for a
hosted deployment.

After a successful deployment, `.deployment/current-image` and
`.deployment/current-revision` record the running release; `current-runner-image`
records the matching project image. Compose commands after
that point use:

```bash
export DEVLOOP_IMAGE=$(cat .deployment/current-image)
export DEVLOOP_CONNECTOR_IMAGE=$(cat .deployment/current-connector-image)
docker compose --env-file .env.production -f compose.yaml -f compose.production.yaml ps -a
docker compose --env-file .env.production -f compose.yaml -f compose.production.yaml logs --tail=50 web worker publisher connector
systemctl --user status devloop-runner.service
tail -50 .deployment/runner.log
```

The next-loop priority upgrade uses additive migration `0012_next_loop_priority`.
Normal deployment backs up the database before adding the empty pending field;
existing projects, cycles and connections survive. Check schema 0012, the project
priority form, its OpenAPI operation and read-only project/progress responses
after deployment. Do not start a loop or overwrite an operator's priority for a
smoke check. Pending priorities and cycle snapshots are part of the database
backup; explicit downgrade loses pending text, so retain the matching backup and
image for reviewed restoration.

## Host runner operations

For intermittent workspace errors, compare authenticated project/progress requests
with readiness and the project list. Readiness alone does not establish that the
progress view works. Check CPU pressure/steal, available memory, disk space,
container restarts/OOM state and PostgreSQL statement timeouts. Do not print raw
SQL parameters or complete provider/credential logs. Progress and lease reads
must not fetch full source/candidate contexts; these payloads grow independently
of the small status response. A slow or timed-out browser interaction is separate
from a missing execution owner: inspect current job leases and completed tool
calls before considering recovery. Never restart a live Goal merely because an
HTTP observation failed.

Deployment requires Python 3.13, uv, Docker access for the deploy account, and a
working systemd user manager. `scripts/runner-service.py` writes mode-600
`.deployment/runner.env` with only the private database URL, runner image,
revision and container slot count. It copies no operator/provider secrets.
The generated unit lives at `~/.config/systemd/user/devloop-runner.service`.
`loginctl enable-linger deploy` keeps it running after logout; deployment enables
this through the host's existing policy. A host that denies it must have lingering
provisioned by its administrator before declaring execution available.

The account and container-engine access are trusted infrastructure. The service
runs no target code on the host. Job containers receive no home mounts, sockets
or credentials. The app/worker/publisher images need no Docker access. Preserve
the private network and absence of database host ports. Docker's internal network
does not publish the configured loopback port on this host. Deployment instead
inspects the selected Compose database container and resolves its existing private
bridge address; Linux host-to-bridge access needs no extra network or public port.
After recreating the database independently of deployment, rerun `make deploy`
so the service configuration follows any changed private address.

`scripts/prepare-runner-release.py` installs a non-editable package and locked
runtime dependencies under `.deployment/runner-releases/<SHA>`, with pinned
migration metadata. It forces a rebuild of DevLoop itself and verifies installed
files against a source hash manifest before activation, preventing stale local
wheel reuse when only source files change. The unit runs that release with Python `-I`, not the editable
development environment. Keep the current and previous releases; remove old
directories only after verifying no service references them. Do not edit a
running release. Broker logs are masked and appended to protected
`.deployment/runner.log`; archive/rotate this file during a stopped service
window when needed. It is not part of the application database backup.
An unexpected runner task failure records its exception classes, SQLSTATE if present, and code locations,
including chained causes, before recovery. Recoverable tool failures use the same
redacted diagnostic without restarting the broker. Exception messages, SQL parameters and local values are omitted
because they may contain credentials or project data. Use these locations to
diagnose repeated recovery; never enable raw SQL or provider exception logging.

Use `systemctl --user stop devloop-runner.service` to stop the broker. Its signal
handler terminates its jobs and reconciles slots; forcibly interrupted jobs are
reconciled by the next broker after lease expiry. `restart` reruns the isolation
probe and resumes the saved candidate and native Goal without a session deadline. If Docker is
unavailable, capacity remains occupied until cleanup can be verified. Do not
manually release attempts or run target code on the host to bypass this state.

To inspect all services against the expected revision:

```bash
docker compose --env-file .env.production -f compose.yaml -f compose.production.yaml exec -T web python - < scripts/verify-processes.py
```

Deployment defaults to four runner threads. This bounds concurrent containers; it is not a time or usage budget. A single
Codex session handles one development feature at a time. Any future expansion
must preserve the database pool identity and exclusive ownership protocol.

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

1. Confirm web/database health and worker/publisher/runner/connector availability with the commands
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
4. With the existing credentials, verify Workspace, project/settings pages, guides, assets,
   OpenAPI, status, and readiness in HTTPS. Use a browser or protected curl credential
   input; never put the password into shell history/process arguments. Check
   mobile width and keyboard navigation when changing the UI.
5. Record source SHA, image ID, migration revision, backup path, check results,
   and any unavailable checks in the issue. Origin/internal-network verification
   plus a public 401 proves routing/access-control components but must not be
   described as a completed signed-in public-browser check.

## Backup and restore

The database stores project objectives/targets, cycles, leased stage jobs, dynamic
commands, candidate snapshots, release evidence, connections and mutation receipts. All records are retained indefinitely in this release.
Treat objectives, source snapshots, command output and receipt snapshots as private operator data. Keep at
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
explicit recovery operation after stopping web/worker/publisher/connector and the host runner,
confirming its job containers have stopped, saving the current state,
and selecting a compatible image; restoring a backup can discard newer data.
For the disposable restore check, use a unique database name, create it with
`createdb`, pipe the archive through `pg_restore --no-owner --no-acl -d <name>`,
check `alembic_version` and all workspace/workflow entity counts,
then drop only that temporary database after verification. `make integration`
performs a synthetic dump/restore check in its own disposable container.

## Rollback

For a compatible schema, stop the host runner, set `DEVLOOP_IMAGE` to the recorded
previous immutable image and `DEVLOOP_CONNECTOR_IMAGE` to its matching connection
image, then use the same production Compose arguments with
`up -d --no-build --no-deps web worker publisher connector`. Use the retained broker release
for that revision (or prepare it from its validated checkout), then generate the
runner environment/unit with the current database container ID, install it, reload the user manager and
restart the runner as in `scripts/deploy.sh`. Verify all process/image revisions,
isolation, readiness, and HTTPS
before updating `.deployment/current-image` / `current-revision` to match. Do not
run an older migration container or downgrade automatically. Incompatible schemas
need a reviewed forward fix or an explicitly approved restore from backup.
Migration 0011 is an explicitly approved destructive project reset. Previous images expect their old migration head and
will fail readiness after an upgrade. Prefer a reviewed forward fix. Never
downgrade `0002_workspace`, `0003_workflows`, `0004_connections` or `0005_publishing` on a live database: downgrades drop
workspace/workflow tables and data. A restore requires explicit operator recovery
authorization and a compatible image.

For a first-deployment proxy failure, restore the saved shared Caddy files,
validate, and reload; leave unrelated routes unchanged. Stopping DevLoop does not
require removing its database volume or altering shared proxy authentication.


## Connection service

ADR 004 adds the `connector` container, immutable image
`local/devloop-connections:<SHA>`, dedicated `devloop_connection_credentials`
volume and an outbound network. It shares the private database network but has no
published ports, Docker socket, host home or operator access secrets. It runs as
UID 10001, with a read-only root, dropped capabilities, no new privileges, bounded
CPU/memory/processes and temporary storage. The image includes OpenSSH and pinned
Codex 0.155.0. The ordinary web/worker/publisher image does not include that runtime.

`make deploy` builds both application images and the project runner. It stops the
connector before taking a mode-600 credential-volume archive alongside the
PostgreSQL backup. Credential archives contain private keys/tokens: protect them
as secrets and encrypt any off-host copy. The initial empty volume is owned by
UID 10001; the service enforces directory/file permissions. Never mount it in a
target job or the web container. A volume lock permits one connection service.

Before the first rollout, install both tracked snippets, `deploy/devloop.caddy`
and `deploy/devloop-logging.caddy`, into `/srv/apps/platform/caddy/`, preserving
protected backups. Keep the upstream import in the authenticated fallback handle.
Add `import devloop-logging.caddy` at the **dev domain site level**, outside its
existing authentication `route`. Caddy orders this scoped log exclusion before
that route, so even a callback rejected with 401 cannot log its query code.
An exclusion inside the upstream handle is too late for authentication failures.
Validate the complete Caddy configuration and reload; Basic authentication,
operator assertions and unrelated routes must remain intact. Verify synthetic
callback requests with and without authentication are absent from proxy logs,
while ordinary requests still appear. `make integration` tests this ordering
against a disposable Caddy server. Uvicorn access logging is
also disabled in the application image. The callback remains behind the operator
gate and requires a CSRF-protected confirmation before its encrypted code is queued.

After deployment, the process verifier requires the connector heartbeat on the
same revision as the other services. `/api/v1/connections` exposes availability
and actual saved verification state. It does not assert that provider accounts
have been authorized. Visit **Settings → Integrations** to finish those human
sign-in steps. Missing credentials must remain a visible unconnected state.

For recovery, inspect container status and the sanitized connector logs with the
same production Compose arguments used above. Never print the credential volume,
rendered environment, callback query, or raw provider output. A failed operation
can be retried through the UI. Do not copy credentials from the host operator’s
personal Codex or SSH directories. Stop the connector before restoring its volume;
restore the matching database/volume backup or reconnect providers. No automatic
schema downgrade or secret restore is performed. Keep the prior image, volume
backup and database backup together for reviewed recovery.

## Static application release recipe

ADR 007 permits a separate, explicitly selected static application. The operator
configures its GitHub repository, canonical SSH child folder, unused loopback
port and required public HTTPS origin on the project form. The first target is
`ThibaultLeveau/beauf_land`, `/home/deploy/projects/beauf_land`, and
`https://beauf.thibault-leveau.com`. DNS and a route for that exact origin must be
provisioned separately; cycle models cannot change proxy or DNS configuration.

The SSH account needs Python 3, a systemd user manager and lingering enabled.
The existing pinned SSH identity/key is reused. The connector sends the packaged
fixed recipe and validated source as data, with no target-selected shell command.
No target package installation, build script or server-side code executes there.
The target folder must be empty or already marked as this project's recipe.
Existing unrelated directories, symlink parents and conflicting services are rejected.

A successful first release creates:

- `.devloop-target.json`: fixed recipe/project ownership marker.
- `releases/<merged SHA>/`: regular immutable text files and a generated revision/digest manifest.
- `current`: an atomically replaced pointer to the selected release.
- `.previous-release`: the prior pointer retained for recovery.
- `.devloop-server.py` and `.devloop-server.json`: the trusted static server and fixed configuration.
- `~/.config/systemd/user/devloop-target-<project UUID>.service`: enabled service running
  `/usr/bin/python3 -I` on that trusted script; target source is never imported.

The static server binds `127.0.0.1:<port>`. A containerized reverse proxy can use
an explicitly provisioned Unix socket in a directory already shared with it;
only the socket is exposed, not host home or target source. For this host, provision
`/srv/apps/platform/caddy/targets/beauf.sock`, accessible inside the existing proxy
as `/etc/caddy/targets/beauf.sock`. A new target refuses an existing socket.
The Unix listener queues up to 128 pending connections. The former Python default
of five could reject simultaneous proxy connections during HTTP/2 asset loading,
returning 502 responses without a JavaScript/CSS MIME type (issue #69).

For an existing installation, normal platform deployment does not overwrite the
installed trusted server: the fixed recipe deliberately rejects different source.
With the project stopped, back up `.devloop-server.py` outside the served tree,
verify it matches the previously deployed platform source, and atomically replace
it with `src/devloop/execution/static_server.py` from validated `main` (mode 0444).
Restart only that target's existing systemd user service. Keep its configuration,
release pointers, immutable files and proxy route unchanged. Verify loopback and
public health retain the exact revision/digest, then load JS/CSS concurrently
through HTTPS and check every status, MIME type and body. On failure, restore the
backed-up server atomically and restart the same service. This is an operator
migration of trusted serving code, never execution of target code.

The socket carries public static HTTP only. Keep the parent directory protected
against replacement by unrelated users.

The operator-owned route is limited to the selected hostname:

```caddy
beauf.thibault-leveau.com {
    encode zstd gzip
    header X-Content-Type-Options nosniff
    header Referrer-Policy strict-origin-when-cross-origin
    reverse_proxy unix//etc/caddy/targets/beauf.sock
}
```

Back up the shared Caddy configuration, add only that separate route, validate
inside the existing proxy and reload. Preserve DevLoop's Basic authentication,
operator assertion, no-index headers, legacy subpaths and all other domains.
The game domain is public; no DevLoop operator/provider credentials are forwarded.
Point its A record at the selected server and confirm TLS before declaring a live
release verified. Never change nameservers or email records for this deployment.

Each deployment saves a preflight pointer in PostgreSQL before transferring files.
The fixed script serializes the release with a file lock, verifies immutable
content, switches atomically, restarts the fixed service and checks its exact
revision/digest and served index. A failed local restart/readiness check restores
the saved previous pointer and attempts to restart it; an initial failed release
stops the service. An unconfirmed rollback remains an attention condition, never a
successful cycle. The connector additionally checks public HTTPS revision/index
for the configured origin. A public-routing failure leaves the locally verified
release intact and waits for reconciliation.

After an interrupted deployment, reconcile the same stage. Never delete an
unconfirmed staging directory, release pointer or service to force a check green.
Inspect the saved checkpoint, `systemctl --user status devloop-target-<UUID>.service`
and target files first. Stop the loop before changing deployment configuration;
changing an already-installed serving recipe/port/socket requires an explicit
operator migration because the fixed installer refuses incompatible service files.
Keep current and previous releases. Old releases are retained until an operator
archives them; back up the target releases/configuration separately from DevLoop's
PostgreSQL and credential volumes. Rebuild source from Git only after verifying
the recorded merge revision and release digest.

## Single Goal reset upgrade

Issue #56 and ADR 009 authorize migration `0011_single_goal_loop`. It resets project,
chat, fixture, template, decision and old development state while preserving all
configured connection rows and dedicated credential volumes. No service, proxy,
port or authentication change is needed. The migration cannot be downgraded;
retain a matching pre-reset database, connection/GitHub archives and old images.

Before the reset, stop all DevLoop consumers and archive each explicitly selected
DevLoop-owned target's releases and Git refs. Remove active target code only after
checking ownership and archive integrity. Shared proxy configuration and other
projects remain untouched. Compare saved connection rows before/after migration.
The reset does not automatically start any project.

Verify schema 0011, native Goal/dynamic-tool protocol on the pinned binary,
container isolation, service revisions, protected project/progress/switch routes,
connection state and public HTTPS protection. Verify real Codex file edits,
browser inspection, Stop/Start recovery and repeated actual releases separately
from synthetic CI tests. Record results in the issue.
