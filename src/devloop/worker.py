"""Inert process scaffold. No claims, agents, target execution, or publication."""

import argparse
import logging
import signal
from threading import Event

from devloop.settings import Settings
from devloop.storage.database import database_ready, make_engine

logger = logging.getLogger(__name__)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--once", action="store_true", help="Check database readiness once and exit"
    )
    args = parser.parse_args()
    settings = Settings()
    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(message)s")
    engine = make_engine(settings)
    stop = Event()
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, lambda *_: stop.set())
    try:
        logger.info("Foundation worker idle; scheduling is not implemented")
        while not stop.is_set():
            ready = database_ready(engine)
            if args.once:
                raise SystemExit(0 if ready else 1)
            logger.info("Foundation heartbeat: database_ready=%s; scheduling_enabled=false", ready)
            stop.wait(settings.worker_poll_seconds)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
