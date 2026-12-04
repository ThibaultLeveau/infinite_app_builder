"""Exclusive GitHub credential owner. Target code never runs in this service."""

import fcntl
import logging
import signal
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

from devloop.integrations.connection_jobs import perform
from devloop.integrations.development_github import GitHubDevelopment
from devloop.integrations.github import GitHub
from devloop.integrations.loop_jobs import perform as perform_loop
from devloop.integrations.secrets import PrivateStore
from devloop.settings import Settings
from devloop.storage.connections import ConnectionRepository
from devloop.storage.database import database_ready, make_engine
from devloop.storage.projects import ProjectRepository


def main():
    settings = Settings(_env_file=None)
    logging.basicConfig(level=settings.log_level)
    store = PrivateStore(settings.github_state_dir)
    lock = open(store.path("service.lock"), "a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    engine = make_engine(settings)
    connections, projects = ConnectionRepository(engine), ProjectRepository(engine)
    github, writer = GitHub(store, settings.public_base_url), GitHubDevelopment(store)
    stop, owner, future, recovered = Event(), str(uuid4()), None, False
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, lambda *_: stop.set())
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            while not stop.is_set():
                if future is not None and future.done() and future.exception():
                    stop.set()
                    raise RuntimeError("Publisher cleanup requires service recovery")
                try:
                    if database_ready(engine):
                        if not recovered:
                            projects.recover("github", owner)
                            recovered = True
                        connections.heartbeat(
                            store.public_key(), settings.revision, kinds=("github",)
                        )
                        projects.heartbeat("publisher", owner, settings.revision)
                        if future is None or future.done():
                            if job := connections.claim("github", owner):
                                future = pool.submit(perform, github, connections, job, owner, stop)
                            elif claim := projects.claim("github", owner):
                                future = pool.submit(
                                    perform_loop, writer, projects, claim, owner, stop
                                )
                except Exception:
                    logging.warning("Publisher queue unavailable; saved checkpoints are retained")
                stop.wait(1)
    finally:
        engine.dispose()
        lock.close()


if __name__ == "__main__":
    main()
