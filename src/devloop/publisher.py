"""Trusted publisher: GitHub credentials/writes and separate fixture simulation."""

import fcntl
import logging
import signal
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

from devloop.integrations.common import Cancelled, ConnectionFailure
from devloop.integrations.connection_jobs import perform
from devloop.integrations.development_github import GitHubDevelopment
from devloop.integrations.development_jobs import perform as perform_development
from devloop.integrations.github import GitHub
from devloop.integrations.publishing import GitHubPublishing
from devloop.integrations.secrets import PrivateStore
from devloop.settings import Settings
from devloop.storage.connections import ConnectionRepository
from devloop.storage.database import database_ready, make_engine
from devloop.storage.development import DevelopmentRepository
from devloop.storage.publishing import PublicationRepository
from devloop.storage.runs import RunRepository
from devloop.storage.workspace import WorkspaceError
from devloop.workflow.runs import Workflows


class PublicationProgress:
    def __init__(self, repository, identity, owner, stop):
        self.repository, self.identity, self.owner, self.stop = repository, identity, owner, stop

    def check(self):
        if self.stop.is_set() or not self.repository.progress(self.identity, self.owner):
            raise Cancelled()

    def save(self, checkpoint):
        if self.stop.is_set() or not self.repository.progress(
            self.identity, self.owner, checkpoint
        ):
            raise Cancelled()


def publish(provider, repository, claim, owner, stop):
    try:
        result = provider.run(claim, PublicationProgress(repository, claim["id"], owner, stop))
        repository.finish(claim["id"], owner, result=result)
    except Cancelled:
        repository.finish(
            claim["id"],
            owner,
            message=(
                "GitHub access changed or publishing stopped. "
                "Verify access, then reconcile this request."
            ),
        )
    except ConnectionFailure as error:
        repository.finish(claim["id"], owner, message=str(error))
    except Exception:
        logging.warning("GitHub publication interrupted; reconcile from its saved checkpoints")
        repository.finish(
            claim["id"],
            owner,
            message="Publishing could not be confirmed. Check GitHub and reconcile this request.",
        )


def main():
    settings = Settings(_env_file=None)
    logging.basicConfig(level=settings.log_level)
    store = PrivateStore(settings.github_state_dir)
    lock = open(store.path("service.lock"), "a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit("The GitHub credential volume is already in use") from None
    engine = make_engine(settings)
    repository = RunRepository(engine)
    connections = ConnectionRepository(engine)
    publications = PublicationRepository(engine)
    development = DevelopmentRepository(engine)
    workflows = Workflows(repository)
    github, writer = GitHub(store, settings.public_base_url), GitHubPublishing(store)
    developer = GitHubDevelopment(store)
    public_key = store.public_key()
    stop, owner = Event(), str(uuid4())
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, lambda *_: stop.set())
    future = None
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            while not stop.is_set():
                try:
                    if database_ready(engine):
                        repository.heartbeat("publisher", owner, settings.revision)
                        connections.heartbeat(public_key, settings.revision, kinds=("github",))
                        if future is None or future.done():
                            if job := connections.claim("github", owner):
                                future = pool.submit(perform, github, connections, job, owner, stop)
                            elif claim := publications.claim(owner):
                                future = pool.submit(
                                    publish, writer, publications, claim, owner, stop
                                )
                            elif claim := development.claim("github", owner):
                                future = pool.submit(
                                    perform_development, developer, development, claim, owner, stop
                                )
                        claim = repository.claim(owner, publisher=True)
                        if claim:
                            try:
                                workflows.publish(claim)
                            except (ValueError, WorkspaceError):
                                repository.cleanup(
                                    claim["attempt"]["id"],
                                    "Publication evidence or ownership could not be verified.",
                                )
                except Exception:
                    logging.warning(
                        "Publisher queue unavailable; saved operations need reconciliation"
                    )
                stop.wait(1)
    finally:
        engine.dispose()
        lock.close()


if __name__ == "__main__":
    main()
