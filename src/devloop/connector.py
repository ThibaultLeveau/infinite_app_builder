"Credential owner for provider setup, native Codex Goals and fixed SSH releases."

import fcntl
import logging
import signal
import threading
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from devloop.integrations.codex import Codex
from devloop.integrations.codex_loop import CodexLoop
from devloop.integrations.connection_jobs import perform
from devloop.integrations.development_ssh import SSHDevelopment
from devloop.integrations.loop_jobs import perform as perform_loop
from devloop.integrations.secrets import PrivateStore
from devloop.integrations.ssh import SSH
from devloop.settings import Settings
from devloop.storage.connections import ConnectionRepository
from devloop.storage.database import database_ready, make_engine
from devloop.storage.projects import ProjectRepository


def main():
    settings = Settings(_env_file=None)
    logging.basicConfig(level=settings.log_level)
    store = PrivateStore(settings.connection_state_dir)
    lock = open(store.path("service.lock"), "a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    engine = make_engine(settings)
    connections, projects = ConnectionRepository(engine), ProjectRepository(engine)
    codex = Codex(store)
    codex.service_lock_fd = lock.fileno()
    setup = {"codex": codex, "ssh": SSH(store)}
    work = {"codex": CodexLoop(codex), "ssh": SSHDevelopment(store)}
    stop, owner, futures = threading.Event(), str(uuid4()), {}
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, lambda *_: stop.set())
    recovered = False
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            while not stop.is_set():
                if any(f.done() and f.exception() for f in futures.values()):
                    stop.set()
                    raise RuntimeError("Connection consumer cleanup requires service recovery")
                try:
                    if database_ready(engine):
                        if not recovered:
                            projects.recover("codex", owner)
                            projects.recover("ssh", owner)
                            recovered = True
                        connections.heartbeat(
                            store.public_key(), settings.revision, kinds=("codex", "ssh")
                        )
                        projects.heartbeat("connector", owner, settings.revision)
                        for kind in setup:
                            if kind in futures and not futures[kind].done():
                                continue
                            if job := connections.claim(kind, owner):
                                futures[kind] = pool.submit(
                                    perform, setup[kind], connections, job, owner, stop
                                )
                            elif claim := projects.claim(kind, owner):
                                futures[kind] = pool.submit(
                                    perform_loop, work[kind], projects, claim, owner, stop
                                )
                except Exception:
                    logging.warning("Connection queue temporarily unavailable")
                stop.wait(0.5)
    finally:
        engine.dispose()
        lock.close()


if __name__ == "__main__":
    main()
