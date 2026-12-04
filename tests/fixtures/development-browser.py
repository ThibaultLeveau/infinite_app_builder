"""Persist clearly synthetic historical evidence for the disposable browser journey."""

import sys
from datetime import timedelta

from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from devloop.settings import Settings
from devloop.storage.database import make_engine
from devloop.storage.decisions import decision_context
from devloop.storage.development import token_budget_reason
from devloop.storage.development_models import DevelopmentCycle as Cycle
from devloop.storage.development_models import DevelopmentJob as Job
from devloop.storage.development_models import DevelopmentLoop as Loop
from devloop.storage.runs import db_time
from devloop.workflow.development import CONSUMERS, digest

settings = Settings(_env_file=None)
assert settings.environment == "test"
assert make_url(settings.database_url.get_secret_value()).database == "devloop_test"
assert settings.public_base_url == "http://127.0.0.1:18719"
engine = make_engine(settings)
with Session(engine) as session, session.begin():
    loop = session.get(Loop, sys.argv[1])
    assert loop and loop.state == "running"
    clock = db_time(session)
    loop.cycle_count += 1
    cycle = Cycle(
        project_id=loop.project_id,
        number=loop.cycle_count,
        state="succeeded",
        stage="deploy",
        objective="Synthetic browser journey",
        instruction="Synthetic test evidence only",
        template_id="continuous_improvement",
        config=loop.config,
        tokens=1234,
        model_calls=4,
        deadline=clock + timedelta(minutes=30),
        finished_at=clock,
        context={
            "analyse": {"title": "Synthetic completed improvement"},
            "candidate_digest": "d" * 64,
            "verify": {
                "passed": True,
                "source_digest": "d" * 64,
                "checks": [
                    {
                        "name": "Synthetic verification",
                        "exit_code": 0,
                        "output": "Synthetic browser-only evidence.",
                    }
                ],
            },
            "review": {
                "passed": True,
                "summary": "Synthetic review",
                "findings": [],
                "release_note": {
                    "category": "feature",
                    "title": "Explore another garden",
                    "summary": "A new garden offers fresh challenges and a reason to return.",
                    "how_to_try": "Complete your first garden, then choose Next garden.",
                },
            },
            "publish": {"head_sha": "b" * 40, "number": 2, "source_digest": "d" * 64},
            "merge": {
                "merged": True,
                "checks_passed": True,
                "head_sha": "b" * 40,
                "merge_sha": "c" * 40,
            },
            "deploy": {"ready": True, "revision": "c" * 40, "source_digest": "d" * 64},
        },
    )
    exhausted = len(sys.argv) > 2 and sys.argv[2] == "exhausted"
    budget_empty = len(sys.argv) > 2 and sys.argv[2] == "budget-empty"
    if exhausted:
        candidate = {
            "index.html": "<main>Synthetic retained candidate</main>",
            "game.test.mjs": "// Synthetic browser-only test fixture",
        }
        cycle.state, cycle.stage = "attention", "verify"
        cycle.reason = "Synthetic revision budget exhausted."
        cycle.config = {**loop.config, "max_iterations": 1}
        cycle.context = {
            "candidate": candidate,
            "candidate_digest": digest(candidate),
            "source": {},
            "base_sha": "b" * 40,
            "repository_id": loop.config["repository_id"],
            "operator_decisions": decision_context(session, loop.project_id),
            "verify": {
                "passed": False,
                "checks": [
                    {
                        "name": "Synthetic failed check",
                        "exit_code": 1,
                        "output": "Synthetic retained failure.",
                    }
                ],
            },
        }
        loop.state, loop.reason = "attention", cycle.reason
        loop.version += 1
    if budget_empty:
        cycle.state, cycle.stage = "attention", "plan"
        cycle.tokens = cycle.config["max_tokens"] + 15
        cycle.reason = token_budget_reason(cycle)
        cycle.context = {"operator_decisions": decision_context(session, loop.project_id)}
        loop.state, loop.reason = "attention", cycle.reason
        loop.version += 1
    session.add(cycle)
    session.flush()
    stages = list(CONSUMERS)
    if exhausted:
        stages = stages[: stages.index("verify") + 1]
    if budget_empty:
        stages = ["snapshot", "plan"]
    for sequence, stage in enumerate(stages, 1):
        session.add(
            Job(
                cycle_id=cycle.id,
                sequence=sequence,
                stage=stage,
                consumer=CONSUMERS[stage],
                state="attention" if budget_empty and stage == "plan" else "succeeded",
                ready_at=clock,
                finished_at=clock,
            )
        )
engine.dispose()
