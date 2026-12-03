"""Persist clearly synthetic historical evidence for the disposable browser journey."""

import sys
from datetime import timedelta

from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from devloop.settings import Settings
from devloop.storage.database import make_engine
from devloop.storage.development_models import DevelopmentCycle as Cycle
from devloop.storage.development_models import DevelopmentJob as Job
from devloop.storage.development_models import DevelopmentLoop as Loop
from devloop.storage.runs import db_time
from devloop.workflow.development import CONSUMERS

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
            "verify": {
                "checks": [
                    {
                        "name": "Synthetic verification",
                        "exit_code": 0,
                        "output": "Synthetic browser-only evidence.",
                    }
                ]
            },
            "review": {"passed": True, "summary": "Synthetic review", "findings": []},
        },
    )
    session.add(cycle)
    session.flush()
    for sequence, (stage, consumer) in enumerate(CONSUMERS.items(), 1):
        session.add(
            Job(
                cycle_id=cycle.id,
                sequence=sequence,
                stage=stage,
                consumer=consumer,
                state="succeeded",
                ready_at=clock,
                finished_at=clock,
            )
        )
engine.dispose()
