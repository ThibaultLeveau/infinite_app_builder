# Your workspace, explained.

Everything you need to organize projects, keep conversations in context, and
prepare the tools behind your development workflow.

DevLoop is a personal workspace for continuous application development. This
release delivers **projects, project folders, saved chats, integration profiles,
five workflow templates, explicitly configured static application development,
real provider connections, and concurrent fixture workflows with a live graph**.
Your records and execution evidence persist in PostgreSQL across restarts.

!!! note "Choose the workflow you intend to run"
    **Development** generates, tests, publishes, merges and deploys a separately
    configured static application. Continuous improvement repeats bounded cycles
    until paused. Saving settings starts no work. **Fixture workflows** use
    deterministic agents, real isolated checks and simulated publication.
    Chats still save messages only. Connect GitHub, Codex and SSH in Settings first.

## Start here

| What you want to do | Guide |
| --- | --- |
| Create a project and start a saved conversation | [Use your workspace](usage.md) |
| Connect GitHub, Codex or Remote SSH | [Connect your tools](integrations.md) |
| Configure an objective and run a static application workflow | [Workflow templates](workflow-templates.md) |
| Watch fixture agents and revisions run | [Agent workflows](agent-workflows.md) |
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
