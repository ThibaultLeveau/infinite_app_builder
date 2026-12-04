# The single workflow

The only runtime workflow is **plan next feature → Codex Goal → release**.
See [Usage](usage.md) for the controls and [Architecture](architecture.md) for the
service boundaries. The previous fixture engine, workflow catalog, multi-role
assignments and conversation/decision product have been removed by the approved reset.

The planner receives the project's objective and recent delivered features and
returns a short ordinary-language feature request. The developer receives a native
persistent Goal at `xhigh` reasoning. It can read/edit the complete candidate,
execute commands and inspect browser screenshots in its isolated container.
It maintains project guidance, chooses an implementation and verifies the visible
result. No schema-shaped code proposal, file partition, local time budget or
correction counter limits that work.

A fresh container runs release checks. Failed checks return to that same Goal.
Successful checks authorize only the trusted publisher's fixed GitHub sequence;
branch protection and exact commit checks remain mandatory. The connector then
executes the fixed static release recipe and checks the public revision. Exactly
one verified release completes the cycle, then the scheduler begins the next one.
