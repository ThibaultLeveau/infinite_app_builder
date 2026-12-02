"""Trusted host process: consume leased jobs and supervise isolated containers."""

import argparse
import hashlib
import logging
import signal
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

from devloop.execution.docker import DockerRunner, RunnerError
from devloop.settings import Settings
from devloop.storage.database import database_ready, make_engine
from devloop.storage.runs import RunRepository
from devloop.workflow.runs import Workflows, job_input, validated_result


def execute_claim(runner, repository, claim, stop):
    identity, owner = claim["attempt"]["id"], claim["attempt"]["owner"]
    result = None
    try:
        raw = runner.execute(
            identity, job_input(claim), lambda: repository.renew(identity, owner), stop
        )
        result = validated_result(claim["node"]["role"], raw)
    except Exception:
        logging.warning("Job %s stopped; execution or output validation failed", identity)
    try:
        runner.remove(identity)
        accepted = result is not None and Workflows(repository).finish(claim, result)
        if not accepted:
            repository.cleanup(
                identity, "Container cleanup confirmed; attempt ended without an accepted result."
            )
    except Exception:
        logging.warning("Job %s awaits reconciliation; capacity remains occupied", identity)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe", action="store_true", help="Verify the isolated image and exit")
    args = parser.parse_args()
    settings = Settings(_env_file=None)
    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(message)s")
    url = make_url(settings.database_url.get_secret_value())
    pool_id = hashlib.sha256(f"{url.host}:{url.port}/{url.database}".encode()).hexdigest()[:16]
    stop = Event()
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, lambda *_: stop.set())
    runner = DockerRunner(settings.runner_image, pool_id, settings.job_timeout_seconds)
    # Startup probes are outside workflow capacity and must not be reaped by another broker.
    DockerRunner(settings.runner_image, pool_id + "-probe-" + str(uuid4())).verify_isolation(stop)
    logging.info("Runner isolation verified; image=%s", runner.image)
    if args.probe:
        return
    engine = make_engine(settings)
    repository = RunRepository(engine)
    owner = "runner-" + str(uuid4())
    futures = set()
    try:
        with ThreadPoolExecutor(max_workers=settings.runner_slots) as pool:
            while not stop.is_set():
                try:
                    if database_ready(engine):
                        repository.heartbeat("runner", owner, settings.revision)
                        for attempt in repository.reap_candidates():
                            runner.remove(attempt["id"])
                            repository.cleanup(
                                attempt["id"],
                                "Old container stopped; execution capacity released.",
                            )
                        # Inventory before ownership so new claims cannot look like orphans.
                        containers = runner.containers()
                        occupied = repository.occupied_ids()
                        for identity in containers:
                            if identity not in occupied:
                                runner.remove(identity)
                        futures = {f for f in futures if not f.done()}
                        while len(futures) < settings.runner_slots and not stop.is_set():
                            claim = repository.claim(owner)
                            if not claim:
                                break
                            futures.add(pool.submit(execute_claim, runner, repository, claim, stop))
                except (SQLAlchemyError, RunnerError):
                    logging.warning("Runner unavailable; retaining ownership for reconciliation")
                stop.wait(1)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
