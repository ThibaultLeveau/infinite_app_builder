# Evolution

The approved product direction is the single autonomous Goal loop in
[ADR 009](decisions/009-single-goal-loop.md), requested and approved in
[issue #56](https://github.com/ThibaultLeveau/infinite_app_builder/issues/56).

The reset preserves configured connections, authentication and service boundaries.
It removes chats, project folders, fixture workflows, workflow templates,
multi-role development graphs and the old cycle budget model. A project now has
one objective and one Marche/Arrêt control. Development runs inside a container;
publication and deployment remain deterministic trusted operations.

Future work must improve the reliability and visible outcomes of this workflow.
Additional execution recipes, network access, backend targets, storage/auth changes
or services require explicit architectural approval. No roadmap item authorizes
such expansion. Historical ADRs and the preserved milestone brief are references,
not the current implementation plan.
