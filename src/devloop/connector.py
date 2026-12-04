"""Dedicated provider connection service. No agent work runs in HTTP handlers."""

import fcntl
import logging
import signal
import threading
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from devloop.agents.development import MAX_PARALLEL_DEVELOPERS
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


def submit_work(pool, futures, providers, developers, repository, development, owner, stop):
    """Drain available capacity; setup stays exclusive with same-provider turns."""
    futures[:] = [entry for entry in futures if not entry[0].done()]
    for kind in providers:
        active = [entry for entry in futures if entry[1] == kind]
        if any(entry[2] for entry in active):
            continue
        if not active and (job := repository.claim(kind, owner)):
            futures.append(
                (pool.submit(perform, providers[kind], repository, job, owner, stop), kind, True)
            )
            continue
        maximum = MAX_PARALLEL_DEVELOPERS if kind == "codex" else 1
        while len(active) < maximum and not stop.is_set():
            claim = development.claim(kind, owner)
            if not claim:
                break
            entry = (
                pool.submit(perform_development, developers[kind], development, claim, owner, stop),
                kind,
                False,
            )
            futures.append(entry)
            active.append(entry)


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
    providers["codex"].service_lock_fd = lock.fileno()
    recovered = False
    developers = {"codex": providers["codex"], "ssh": SSHDevelopment(store)}
    futures = []
    try:
        with ThreadPoolExecutor(max_workers=MAX_PARALLEL_DEVELOPERS + 1) as pool:
            while not stop.is_set():
                try:
                    if database_ready(engine):
                        if not recovered:
                            development.recover_codex(owner)
                            recovered = True
                        repository.heartbeat(public_key, settings.revision, kinds=("codex", "ssh"))
                        submit_work(
                            pool,
                            futures,
                            providers,
                            developers,
                            repository,
                            development,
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
