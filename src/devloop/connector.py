"""Dedicated provider connection service. No agent work runs in HTTP handlers."""

import fcntl
import logging
import signal
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from devloop.integrations.codex import Codex
from devloop.integrations.common import Cancelled, ConnectionFailure
from devloop.integrations.github import GitHub
from devloop.integrations.secrets import PrivateStore
from devloop.integrations.ssh import SSH
from devloop.settings import Settings
from devloop.storage.connections import KINDS, ConnectionRepository
from devloop.storage.database import database_ready, make_engine

logger = logging.getLogger(__name__)


class Progress:
    def __init__(self, repository, job, owner, stop):
        self.repository, self.job, self.owner, self.stop = repository, job, owner, stop
        self.last = 0

    def check(self):
        if self.stop.is_set():
            raise Cancelled()
        if time.monotonic() - self.last > 2:
            if not self.repository.renew(self.job["id"], self.owner):
                raise Cancelled()
            self.last = time.monotonic()

    def challenge(self, value, seconds):
        if not self.repository.publish_challenge(self.job["id"], self.owner, value, seconds):
            raise Cancelled()


def perform(provider, repository, job, owner, stop):
    progress = Progress(repository, job, owner, stop)
    try:
        progress.check()
        result = provider.run(job, progress)
        progress.check()
    except Cancelled:
        return
    except ConnectionFailure as error:
        result = {"status": "error", "message": str(error)}
    except Exception:
        # Never log provider exceptions: they may include callback codes or credential values.
        logger.warning("Connection operation failed for %s", job["kind"])
        result = {
            "status": "error",
            "message": "The connection could not be completed. Retry or check the setup guide.",
        }
    repository.finish(job["id"], owner, result)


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
    engine = make_engine(settings)
    repository = ConnectionRepository(engine)
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    public_key, owner = store.public_key(), str(uuid4())
    providers = {
        "github": GitHub(store, settings.public_base_url),
        "codex": Codex(store),
        "ssh": SSH(store),
    }
    futures = {}
    try:
        with ThreadPoolExecutor(max_workers=3) as pool:
            while not stop.is_set():
                try:
                    if database_ready(engine):
                        repository.heartbeat(public_key, settings.revision)
                        for kind in KINDS:
                            if kind in futures and not futures[kind].done():
                                continue
                            if job := repository.claim(kind, owner):
                                futures[kind] = pool.submit(
                                    perform, providers[kind], repository, job, owner, stop
                                )
                except Exception:
                    logger.warning("Connection queue temporarily unavailable")
                stop.wait(1)
    finally:
        engine.dispose()
        lock.close()


if __name__ == "__main__":
    main()
