"""Trusted, transactional simulated publisher. No agent or target code runs here."""

import logging
import signal
from threading import Event
from uuid import uuid4

from sqlalchemy.exc import SQLAlchemyError

from devloop.settings import Settings
from devloop.storage.database import database_ready, make_engine
from devloop.storage.runs import RunRepository
from devloop.storage.workspace import WorkspaceError
from devloop.workflow.runs import Workflows


def main():
    settings = Settings()
    logging.basicConfig(level=settings.log_level)
    engine = make_engine(settings)
    repository = RunRepository(engine)
    workflows = Workflows(repository)
    stop, owner = Event(), "publisher-" + str(uuid4())
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, lambda *_: stop.set())
    try:
        while not stop.is_set():
            try:
                if database_ready(engine):
                    repository.heartbeat("publisher", owner, settings.revision)
                    claim = repository.claim(owner, publisher=True)
                    if claim:
                        try:
                            workflows.publish(claim)
                        except (ValueError, WorkspaceError):
                            repository.cleanup(
                                claim["attempt"]["id"],
                                "Publication evidence or ownership could not be verified.",
                            )
            except SQLAlchemyError:
                logging.warning("Publisher database unavailable; reconciliation will retry")
            stop.wait(1)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
