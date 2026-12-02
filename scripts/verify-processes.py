"""Verify every execution service has a current heartbeat on the deployed revision."""

import time
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from devloop.settings import Settings
from devloop.storage.database import make_engine
from devloop.storage.runs import db_time
from devloop.storage.runs_models import Heartbeat

settings = Settings()
engine = make_engine(settings)
try:
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        with Session(engine) as session:
            alive = set(
                session.scalars(
                    select(Heartbeat.kind).where(
                        Heartbeat.revision == settings.revision,
                        Heartbeat.seen_at > db_time(session) - timedelta(seconds=10),
                    )
                )
            )
        if {"worker", "runner", "publisher"} <= alive:
            print(f"PASS worker, isolated runner and publisher: {settings.revision}")
            break
        time.sleep(1)
    else:
        raise SystemExit("Execution service heartbeat missing or revision differs")
finally:
    engine.dispose()
