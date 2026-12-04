"""Synthetic graph transitions in the disposable browser DB; no provider work."""

import sys
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from devloop.settings import Settings
from devloop.storage.database import make_engine
from devloop.storage.development_models import DevelopmentCycle as Cycle
from devloop.storage.development_models import DevelopmentJob as Job
from devloop.storage.development_models import DevelopmentLoop as Loop
from devloop.storage.models import LoopSettings, Project
from devloop.storage.runs import db_time
from devloop.workflow.development import CONSUMERS
from devloop.workflow.development_contracts import DevelopmentConfig

settings = Settings(_env_file=None)
assert settings.environment == "test"
assert make_url(settings.database_url.get_secret_value()).database == "devloop_test"
assert settings.public_base_url == "http://127.0.0.1:18719"
engine = make_engine(settings)
if sys.argv[1] == "seed":
    with Session(engine) as session, session.begin():
        clock = db_time(session)
        project = Project(
            name="Garden studio", name_key=f"graph-{uuid4()}", repository="synthetic/graph"
        )
        session.add(project)
        session.flush()
        session.add(
            LoopSettings(
                project_id=project.id,
                template_id="continuous_improvement",
                objective="Build a more expressive garden",
            )
        )
        config = {
            **DevelopmentConfig(directory="/srv/synthetic/graph", port=18999).model_dump(),
            "model": "synthetic-browser-only",
            "max_iterations": 4,
        }
        session.add(
            Loop(
                project_id=project.id,
                repository_key=f"synthetic/{project.id}",
                state="stopped",
                config=config,
                cycle_count=1,
            )
        )
        session.flush()
        previous = Cycle(
            project_id=project.id,
            number=1,
            state="idle",
            stage="analyse",
            objective="Earlier synthetic cycle",
            instruction="Synthetic test only",
            template_id="continuous_improvement",
            config=config,
            deadline=clock,
            finished_at=clock,
        )
        session.add(previous)
        session.flush()
        for sequence, stage in enumerate(["snapshot", "plan", "analyse"], 1):
            session.add(
                Job(
                    cycle_id=previous.id,
                    sequence=sequence,
                    stage=stage,
                    consumer=CONSUMERS[stage],
                    state="succeeded",
                    finished_at=clock,
                )
            )
        print(project.id)
    engine.dispose()
    raise SystemExit(0)

with Session(engine) as session, session.begin():
    loop = session.get(Loop, sys.argv[1])
    assert loop
    mode = sys.argv[2]
    clock = db_time(session)
    if mode == "start":
        assert loop.state == "stopped"
        loop.state, loop.reason = "running", "Synthetic browser graph only; no provider execution."
        loop.version += 1
        loop.cycle_count += 1
        cycle = Cycle(
            project_id=loop.project_id,
            number=loop.cycle_count,
            state="running",
            stage="develop",
            objective="Build a more expressive garden",
            instruction="Synthetic test only",
            template_id="continuous_improvement",
            config=loop.config,
            tokens=84215,
            model_calls=6,
            deadline=clock + timedelta(days=1),
            context={
                "parallel_developers": 5,
                "analyse": {
                    "title": "Bring the garden to life",
                    "evidence": "Synthetic analysis: the scene needs clear movement and feedback.",
                },
                "plan": {
                    "summary": "Add expressive movement, a living garden, and player feedback."
                },
            },
        )
        session.add(cycle)
        session.flush()
        for sequence, stage in enumerate(list(CONSUMERS)[:6], 1):
            session.add(
                Job(
                    cycle_id=cycle.id,
                    sequence=sequence,
                    stage=stage,
                    consumer=CONSUMERS[stage],
                    state="succeeded",
                    finished_at=clock,
                )
            )
        for index, (title, state) in enumerate(
            [
                ("Character & movement", "succeeded"),
                ("Garden atmosphere", "running"),
                ("Mowing feedback", "running"),
                ("Touch controls", "queued"),
                ("Browser journeys", "running"),
            ],
            7,
        ):
            session.add(
                Job(
                    cycle_id=cycle.id,
                    sequence=index,
                    stage="develop",
                    consumer="codex",
                    state=state,
                    owner="synthetic-browser-only",
                    ready_at=clock + timedelta(days=1),
                    lease_until=clock + timedelta(days=1),
                    tokens=1200,
                    task={
                        "title": title,
                        "instruction": "Synthetic assignment: verify keyboard and touch behavior.",
                        "paths": [f"synthetic-{index}.mjs"],
                    },
                )
            )
    else:
        cycle = session.scalar(
            select(Cycle)
            .where(Cycle.project_id == loop.project_id)
            .order_by(Cycle.number.desc())
            .limit(1)
        )
        assert cycle.objective == "Build a more expressive garden"
        jobs = list(
            session.scalars(select(Job).where(Job.cycle_id == cycle.id).order_by(Job.sequence))
        )
        if mode == "advance":
            for job in jobs:
                job.state, job.finished_at = "succeeded", clock
            cycle.stage = "verify"
            cycle.tokens += 500
            session.add(
                Job(
                    cycle_id=cycle.id,
                    sequence=12,
                    stage="verify",
                    consumer="runner",
                    state="running",
                    owner="synthetic-browser-only",
                    ready_at=clock + timedelta(days=1),
                    lease_until=clock + timedelta(days=1),
                )
            )
        elif mode == "correction":
            for job in jobs:
                job.state, job.finished_at = "succeeded", clock
            cycle.iteration, cycle.stage = 2, "partition"
            session.add(
                Job(
                    cycle_id=cycle.id,
                    sequence=13,
                    stage="partition",
                    consumer="codex",
                    batch=2,
                    state="running",
                    owner="synthetic-browser-only",
                    ready_at=clock + timedelta(days=1),
                    lease_until=clock + timedelta(days=1),
                )
            )
            cycle.context = {
                **cycle.context,
                "correction": {
                    "attempt": 1,
                    "stage": "verify",
                    "summary": "Candidate checks failed.",
                    "findings": ["Node behavioral tests: slow movement journey timed out"],
                },
            }
        elif mode == "pause":
            loop.state = "paused"
            loop.version += 1
        elif mode == "resume":
            loop.state = "running"
            loop.version += 1
        elif mode == "complete":
            for job in jobs:
                job.state, job.finished_at = "succeeded", clock
            for sequence, stage in enumerate(
                ["review", "publish", "merge", "deploy"], max(job.sequence for job in jobs) + 1
            ):
                session.add(
                    Job(
                        cycle_id=cycle.id,
                        sequence=sequence,
                        stage=stage,
                        consumer=CONSUMERS[stage],
                        state="succeeded",
                        finished_at=clock,
                    )
                )
            cycle.stage, cycle.state, cycle.finished_at = "deploy", "succeeded", clock
            cycle.context = {
                **cycle.context,
                "candidate_digest": "d" * 64,
                "publish": {"number": 2, "head_sha": "b" * 40, "source_digest": "d" * 64},
                "merge": {
                    "merged": True,
                    "checks_passed": True,
                    "head_sha": "b" * 40,
                    "merge_sha": "c" * 40,
                },
                "deploy": {"revision": "c" * 40, "source_digest": "d" * 64, "ready": True},
                "verify": {
                    "source_digest": "d" * 64,
                    "passed": True,
                    "checks": [
                        {
                            "name": "Synthetic graph check",
                            "exit_code": 0,
                            "output": "Synthetic evidence preserved across live updates.",
                        }
                    ],
                },
                "review": {"passed": True, "summary": "Synthetic review passed.", "findings": []},
            }
            cycle.context = {
                key: value for key, value in cycle.context.items() if key != "correction"
            }
            for job in jobs:
                job.batch = cycle.iteration
            for job in session.new:
                if isinstance(job, Job):
                    job.batch = cycle.iteration
            loop.state = "stopped"
            loop.version += 1
        else:
            raise AssertionError("Unknown fixture transition")
engine.dispose()
