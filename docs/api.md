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

Progress includes `enabled`, `phase` (plan/develop/release/stopped), internal
`stage`, `feature`, `cycle`, `reason`, `goal_status`, `thread_id`, cumulative
`tokens`, actual `services`, `working` and `releases`. Each release has its cycle
number, feature, timestamp, verified revision, public URL and PR URL. It appears
only after the exact revision's HTTPS verification.

## Errors

JSON errors use `{"error":{"code":"…","message":"…"}}` without raw provider,
SQL or secret values. HTTP 401/403 cover access/CSRF, 404 missing objects, 409
version/name/idempotency/state conflicts, 422 invalid input/selection, and 503
unavailable infrastructure. Bodies are bounded to 64 KiB. No HTTP request executes
a model, shell command or external publication directly.
