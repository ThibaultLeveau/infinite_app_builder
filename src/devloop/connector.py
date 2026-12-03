"""Dedicated provider connection service. No agent work runs in HTTP handlers."""

import fcntl
import logging
import signal
import threading
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from devloop.integrations.codex import Codex
from devloop.integrations.connection_jobs import perform
from devloop.integrations.development_jobs import perform as perform_development
from devloop.integrations.development_ssh import SSHDevelopment
from devloop.integrations.secrets import PrivateStore
from devloop.integrations.ssh import SSH
from devloop.settings import Settings
from devloop.storage.connections import ConnectionRepository
from devloop.storage.database import database_ready, make_engine
from devloop.storage.development import DevelopmentRepository

logger = logging.getLogger(__name__)


def main():
    settings = Settings(_env_file=None)
    logging.basicConfig(level=settings.log_level)
    store = PrivateStore(settings.connection_state_dir)
    lock = open(store.path("service.lock"), "a")
    try:
        # Only one consumer may own the credentials, even across duplicate containers.
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit("The connection credential volume is already in use") from None
    # Retire the pre-ADR-005 read-only App; GitHub now belongs only to publisher.
    store.delete("github.json")
    store.delete("github-pending.json")
    engine = make_engine(settings)
    repository = ConnectionRepository(engine)
    development = DevelopmentRepository(engine)
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    public_key, owner = store.public_key(), str(uuid4())
    providers = {
        "codex": Codex(store),
        "ssh": SSH(store),
    }
    developers = {"codex": providers["codex"], "ssh": SSHDevelopment(store)}
    futures = {}
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            while not stop.is_set():
                try:
                    if database_ready(engine):
                        repository.heartbeat(public_key, settings.revision, kinds=("codex", "ssh"))
                        for kind in providers:
                            if kind in futures and not futures[kind].done():
                                continue
                            if job := repository.claim(kind, owner):
                                futures[kind] = pool.submit(
                                    perform, providers[kind], repository, job, owner, stop
                                )
                            elif claim := development.claim(kind, owner):
                                futures[kind] = pool.submit(
                                    perform_development,
                                    developers[kind],
                                    development,
                                    claim,
                                    owner,
                                    stop,
                                )
                except Exception:
                    logger.warning("Connection queue temporarily unavailable")
                stop.wait(1)
    finally:
        engine.dispose()
        lock.close()


if __name__ == "__main__":
    main()
