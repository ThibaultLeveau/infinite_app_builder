"""Verify every execution service has a current heartbeat on the deployed revision."""

import time
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from devloop.settings import Settings
from devloop.storage.connections_models import ConnectionService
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
            connector_ready = all(
                (service := session.get(ConnectionService, identity))
                and service.revision == settings.revision
                and service.seen_at > db_time(session) - timedelta(seconds=10)
                for identity in (1, 2)
            )
        if {"worker", "runner", "publisher"} <= alive and connector_ready:
            print(
                "PASS worker, isolated runner, publisher and connection service: "
                f"{settings.revision}"
            )
            break
        time.sleep(1)
    else:
        raise SystemExit("Execution service heartbeat missing or revision differs")
finally:
    engine.dispose()
