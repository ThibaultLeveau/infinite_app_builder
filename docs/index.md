# Your workspace, explained.

Everything you need to organize projects, keep conversations in context, and
prepare the tools behind your development workflow.

DevLoop is a personal workspace for continuous application development. This
release delivers **projects, project folders, saved chats, integration profiles,
project loop settings, real provider connection setup, and concurrent fixture workflows with a live graph**.
Your records and execution evidence persist in PostgreSQL across restarts.

!!! note "Explicit fixture execution"
    Start a fixture run to see deterministic agents make real Git changes and
    execute isolated checks. Publication is simulated. Chats still save messages
    only; autonomous live coding and scheduled loops remain unavailable.
    Real GitHub, Codex and SSH setup is available under Settings → Integrations.

## Start here

| What you want to do | Guide |
| --- | --- |
| Create a project and start a saved conversation | [Use your workspace](usage.md) |
| Connect GitHub, Codex or Remote SSH | [Connect your tools](integrations.md) |
| Watch agents and revisions run | [Agent workflows](agent-workflows.md) |
| Use DevLoop from scripts | [API guide](api.md) |
| Run and develop the application | [Technical guide](technical.md) |
| Understand the interface conventions | [Design system](design.md) |
| Deploy, back up or restore your workspace | [Deployment](deployment.md) |

## Understand the platform

Read the [architecture](architecture.md) for module and trust boundaries, the
[decisions](decisions/002-workspace.md) for the approved access design, and the
[roadmap](evolution.md) for the distinction between delivered and planned work.
The [next steps](next-steps.md) are the handoff for a future implementation session.

[Open your workspace](https://dev.thibault-leveau.com) with the existing development
credentials. These guides are served behind the same access gate and are also
available in the [source repository](https://github.com/ThibaultLeveau/infinite_app_builder).
