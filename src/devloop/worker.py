"""Persistent scheduling, separate from HTTP and target execution."""

import argparse
import logging
import signal
from threading import Event
from uuid import uuid4

from devloop.settings import Settings
from devloop.storage.database import database_ready, make_engine
from devloop.storage.projects import ProjectRepository


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    settings = Settings()
    logging.basicConfig(level=settings.log_level)
    engine = make_engine(settings)
    repository = ProjectRepository(engine)
    identity, stop = str(uuid4()), Event()
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, lambda *_: stop.set())
    try:
        while not stop.is_set():
            ready = database_ready(engine)
            if ready:
                try:
                    repository.tick()
                    repository.heartbeat("worker", identity, settings.revision)
                except Exception:
                    ready = False
                    logging.warning("Scheduler temporarily unavailable")
            if args.once:
                raise SystemExit(0 if ready else 1)
            stop.wait(1)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
