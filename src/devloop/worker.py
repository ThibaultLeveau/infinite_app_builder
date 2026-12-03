"""Deterministic maintenance in a process separate from HTTP and execution."""

import argparse
import logging
import signal
from threading import Event
from uuid import uuid4

from sqlalchemy.exc import SQLAlchemyError

from devloop.settings import Settings
from devloop.storage.database import database_ready, make_engine
from devloop.storage.development import DevelopmentRepository
from devloop.storage.runs import RunRepository

logger = logging.getLogger(__name__)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="Check readiness and reconcile once")
    args = parser.parse_args()
    settings = Settings()
    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(message)s")
    engine = make_engine(settings)
    repository = RunRepository(engine)
    development = DevelopmentRepository(engine)
    identity = str(uuid4())
    stop = Event()
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, lambda *_: stop.set())
    try:
        while not stop.is_set():
            ready = database_ready(engine)
            if ready:
                try:
                    repository.tick()
                    development.tick()
                    repository.heartbeat("worker", identity, settings.revision)
                    logger.info("Workflow scheduler ready; no target code runs in worker")
                except SQLAlchemyError:
                    ready = False
                    logger.warning("Scheduler database operation unavailable")
            if args.once:
                raise SystemExit(0 if ready else 1)
            stop.wait(min(settings.worker_poll_seconds, 5))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
