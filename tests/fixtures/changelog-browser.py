"""Synthetic release pagination in the disposable browser database only."""

import copy
import sys

from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from devloop.settings import Settings
from devloop.storage.database import make_engine
from devloop.storage.development_models import DevelopmentCycle as Cycle
from devloop.storage.development_models import DevelopmentLoop as Loop

settings = Settings(_env_file=None)
assert settings.environment == "test"
assert make_url(settings.database_url.get_secret_value()).database == "devloop_test"
assert settings.public_base_url == "http://127.0.0.1:18719"
engine = make_engine(settings)
with Session(engine) as session, session.begin():
    loop = session.get(Loop, sys.argv[1])
    assert loop and loop.state == "stopped"
    original = session.scalar(
        select(Cycle).where(Cycle.project_id == loop.project_id, Cycle.state == "succeeded")
    )
    assert original and original.objective == "Synthetic browser journey"
    for _ in range(23):
        loop.cycle_count += 1
        context = copy.deepcopy(original.context)
        context["review"]["release_note"]["title"] = (
            f"A new garden to explore · update {loop.cycle_count}"
        )
        session.add(
            Cycle(
                project_id=loop.project_id,
                number=loop.cycle_count,
                state="succeeded",
                stage="deploy",
                objective=original.objective,
                instruction=original.instruction,
                template_id=original.template_id,
                config=original.config,
                context=context,
                deadline=original.deadline,
                finished_at=original.finished_at,
            )
        )
engine.dispose()
