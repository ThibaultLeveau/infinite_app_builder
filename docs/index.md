# DevLoop

A foundation for turning product objectives into tested application changes.
This repository contains the platform; target applications will live in separate
repositories.

**Delivered: initialization only.** The site is a read-only shell with a real
PostgreSQL connection, migration baseline, health API, idle worker process, and
these guides. No objectives, planner/developer runs, GitHub publisher, or working
objective-to-PR demo exists yet.

| If you want to… | Start here |
| --- | --- |
| Start or inspect the current foundation | [Usage guide](usage.md) |
| Work on the Python package or understand configuration | [Technical guide](technical.md) |
| Understand module responsibilities and future boundaries | [Architecture](architecture.md) |
| Deploy, back up, or roll back the development site | [Deployment](deployment.md) |
| See planned milestones | [Roadmap](evolution.md) |
| Continue in the next prompt | [Next prompt](next-steps.md) |
| Understand why the foundation looks this way | [Decision 001](decisions/001-foundation.md) |
| Read the original future-milestone requirements | [Reference brief](reference/milestone-1-brief.md) |

The hosted application is at <https://dev.thibault-leveau.com> behind the existing
development password gate. The guides are also available directly as Markdown in
[GitHub](https://github.com/ThibaultLeveau/infinite_app_builder).
