# API guide

OpenAPI: `/api/openapi.json`; interactive reference: `/api/docs`.
The hosted domain requires its existing Basic-auth gate. Mutations additionally
require `X-DevLoop-Api-Key` or the trusted operator browser identity plus CSRF.
Use a new UUID `Idempotency-Key` for each action and reuse it only for identical
retries. Do not put credentials in URLs. HTML calls these same application services.

## Project and loop contract

| Method | `/api/v1/` path | Behavior |
| --- | --- | --- |
| GET | `status` | Revision and supported single Goal workflow |
| GET / POST | `projects` | List / create a stopped project |
| GET / PATCH | `projects/{id}` | Read / edit settings while stopped and idle |
| PUT | `projects/{id}/switch` | Explicit desired state; Start resumes, Stop cancels |
| PUT | `projects/{id}/next-loop-priority` | Save/replace one pending priority, or clear with empty text |
| GET | `projects/{id}/progress` | Current stage, feature, Goal, usage, services and latest 30 releases |
| GET | `connections` | Saved connection and service state |
| POST | `connections/{kind}/actions` | Start/check/test/cancel/disconnect provider setup |
| GET | `connections/{kind}/challenge` | Protected current sign-in challenge |
| POST | `project-sources` | Discover repositories/folders or explicitly create an empty repository |
| GET | `project-sources/{id}` | Saved source request result |

Connection payloads, action enums and provider-specific requirements remain in
OpenAPI and the [connection guide](integrations.md). A successful source response
supplies the GitHub/SSH job IDs required for project creation. They must be recent,
completed and belong to the unchanged verified connection.

Create a project with a JSON body like:

```json
{
  "name": "Mon jardin",
  "objective": "Un jeu en 3D avec un homme qui conduit une tondeuse dans un jardin",
  "repository": "owner/separate-target",
  "directory": "/srv/projects/my-garden",
  "github_job_id": "00000000-0000-0000-0000-000000000001",
  "ssh_job_id": "00000000-0000-0000-0000-000000000002",
  "target": {
    "port": 18930,
    "public_url": "https://garden.example.com",
    "proxy_socket": "/srv/proxy/targets/garden.sock"
  }
}
```

The UUIDs above are placeholders; use actual discovery receipts. `proxy_socket`
is optional. The HTTPS origin and port must already be provisioned. Creation
returns HTTP 201 and `enabled:false`. It never starts inference or publication.

Start with `PUT /api/v1/projects/{id}/switch`:

```json
{"enabled": true, "version": 1}
```

Stop with `enabled:false` and the latest returned version. The switch is a desired
state, not a synchronous claim that subprocess cleanup has finished. Progress
`working` remains true until the running owner finishes cleanup. Repeated Start
with the same receipt returns the original response; stale versions return 409.

PATCH accepts `name`, `objective`, `target` and `version`. Saving while stopped
cancels the unfinished cycle; the next Start begins from the new settings.
The project repository/folder identity is immutable. No cycle-start, fixture,
conversation, decision, budget or workflow-template API remains.

To force the next new cycle's subject, send
`PUT /api/v1/projects/{id}/next-loop-priority` with a fresh `Idempotency-Key`
and the latest project version from `GET /api/v1/projects/{id}`:

```json
{"priority": "Ajouter une course à deux joueurs avec un classement", "version": 3}
```

`priority` is required text, at most 4,000 characters, trimmed; empty or
whitespace-only text clears the pending priority. Control characters other than
line breaks and tabs are rejected. The response is HTTP 200 with `ProjectView`,
including `next_loop_priority` and the incremented `version`. The operation works
while running or stopped without changing `enabled`, the objective or active work.
An identical receipt retry returns the original response, even after consumption;
read the project again for current state. Changed receipt payloads and stale
versions return 409. Invalid input returns 422; unknown projects return 404.

Cycle creation atomically copies the priority into that cycle, clears
`next_loop_priority` and increments the project version. Existing cycles never
take a later priority, including during snapshot/planning or Stop/Start recovery.
Consumed priorities are not automatically requeued if a settings edit cancels
the cycle. A pending priority survives settings edits. Empty input clears only
the pending value, never the active cycle's original request.

Progress includes `enabled`, `phase` (plan/develop/release/stopped), internal
`stage`, `feature`, `cycle`, `reason`, `goal_status`, `thread_id`, cumulative
`tokens`, actual `services`, `working` and `releases`. Each release has its cycle
number, feature, timestamp, verified revision, public URL and PR URL. It appears
only after the exact revision's HTTPS verification.
`project_version`, `next_loop_priority` and `cycle_priority` expose the observed
version, pending subject and active cycle's original priority. Empty strings mean
none. The current feature may be the planner's expanded wording of that priority.

## Errors

JSON errors use `{"error":{"code":"…","message":"…"}}` without raw provider,
SQL or secret values. HTTP 401/403 cover access/CSRF, 404 missing objects, 409
version/name/idempotency/state conflicts, 422 invalid input/selection, and 503
unavailable infrastructure. Bodies are bounded to 64 KiB. No HTTP request executes
a model, shell command or external publication directly.
