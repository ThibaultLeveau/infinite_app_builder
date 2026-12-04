"""Trusted broker for credential-free project containers and release checks."""

import fcntl
import hashlib
import logging
import os
import re
import signal
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from devloop.execution.docker import RunnerError, Sandbox
from devloop.integrations.common import Cancelled
from devloop.integrations.loop_jobs import Progress
from devloop.settings import Settings
from devloop.storage.database import database_ready, make_engine
from devloop.storage.models import Cycle, Project
from devloop.storage.projects import ProjectRepository


def log_failure(error):
    # SQL/provider exceptions can contain credentials and complete payloads.
    # Keep their classes and code locations, never messages or local values.
    seen = set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        logging.error("Runner task failed (%s)", type(error).__name__)
        sqlstate = getattr(getattr(error, "orig", None), "sqlstate", None)
        if isinstance(sqlstate, str) and re.fullmatch(r"[A-Z0-9]{5}", sqlstate):
            logging.error("Runner database failure code: %s", sqlstate)
        for frame in traceback.extract_tb(error.__traceback__):
            logging.error(
                "Runner failure location: %s:%d %s",
                Path(frame.filename).name,
                frame.lineno,
                frame.name,
            )
        error = error.__cause__ or error.__context__


def failed_task(futures):
    for future, _ in futures:
        if future.done() and (error := future.exception()):
            log_failure(error)
            return True
    return False


def tool_work(sandbox, repository, claim, owner, stop):
    call, cycle = claim["call"], claim["cycle"]
    identity = cycle["id"]
    last_progress = 0

    def progress():
        nonlocal last_progress
        if stop.is_set():
            raise Cancelled()
        if time.monotonic() - last_progress >= 1:
            if not repository.tool_progress(call["id"], owner):
                raise Cancelled()
            last_progress = time.monotonic()

    try:
        progress()
        sandbox.ensure(identity, cycle["context"].get("candidate", {}), progress)
        tool = call["tool"]
        if tool == "run":
            result = sandbox.invoke(
                identity, "/opt/sandbox_command.py", call["arguments"], progress
            )
            saved = sandbox.invoke(identity, "/opt/sandbox_io.py", {"action": "export"}, progress)
            if not saved.get("success"):
                result["text"] = (
                    result.get("text", "")
                    + "\nWorkspace cannot be saved yet: "
                    + saved.get("text", "")
                )
                result["success"] = False
            repository.finish_tool(call["id"], owner, result, saved.get("files"))
        elif tool in ("image", "export"):
            result = sandbox.invoke(
                identity, "/opt/sandbox_io.py", {"action": tool, **call["arguments"]}, progress
            )
            repository.finish_tool(call["id"], owner, result, result.get("files"))
        else:
            raise RunnerError("Unsupported project tool")
    except Cancelled:
        sandbox.remove(identity)
        repository.finish_tool(
            call["id"],
            owner,
            {"success": False, "text": "Execution stopped. The last completed command is saved."},
        )
    except Exception as error:
        log_failure(error)
        sandbox.remove(identity)
        repository.finish_tool(
            call["id"],
            owner,
            {
                "success": False,
                "text": "The isolated command failed. Inspect the saved files and retry.",
            },
        )


def verify_work(sandbox, repository, claim, owner, stop):
    identity = claim["job"]["id"]
    args = identity, owner, claim["job"]["generation"]
    progress = Progress(repository, claim, owner, stop)
    try:
        sandbox.ensure(identity, claim["cycle"]["context"]["candidate"], progress.check)
        result = sandbox.invoke(identity, "/opt/verify.py", {}, progress.check)
        sandbox.remove(identity)
        repository.finish(*args, output=result)
    except Cancelled:
        sandbox.remove(identity)
        repository.finish(*args, cancelled=True)
    except Exception:
        sandbox.remove(identity)
        repository.finish(
            *args,
            error="Release verification was interrupted. Start again to retry the saved candidate.",
        )


def main():
    settings = Settings(_env_file=None)
    logging.basicConfig(level=settings.log_level)
    pool_id = hashlib.sha256(settings.database_url.get_secret_value().encode()).hexdigest()[:20]
    descriptor = os.open(
        "/tmp/devloop-runner-" + pool_id + ".lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600
    )
    fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    sandbox = Sandbox(settings.runner_image, pool_id)
    sandbox.cleanup()
    sandbox.probe()
    engine = make_engine(settings)
    repository = ProjectRepository(engine)
    owner, stop = str(uuid4()), threading.Event()
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, lambda *_: stop.set())
    futures = []
    try:
        repository.recover("runner", owner)
        with ThreadPoolExecutor(max_workers=settings.runner_slots) as pool:
            while not stop.is_set():
                if failed_task(futures):
                    stop.set()
                    raise RuntimeError("Runner cleanup requires service recovery")
                try:
                    if database_ready(engine):
                        repository.heartbeat("runner", owner, settings.revision)
                        futures = [(f, i) for f, i in futures if not f.done()]
                        with Session(engine) as session:
                            active = set(
                                session.scalars(
                                    select(Cycle.id)
                                    .join(Project)
                                    .where(
                                        Project.enabled.is_(True),
                                        Cycle.state == "active",
                                        Cycle.phase == "develop",
                                    )
                                )
                            )
                        busy = {i for _, i in futures}
                        for identity in list(sandbox.sessions - active - busy):
                            sandbox.remove(identity)
                        if len(futures) < settings.runner_slots:
                            claim = repository.claim_tool(owner)
                            if claim:
                                futures.append(
                                    (
                                        pool.submit(
                                            tool_work, sandbox, repository, claim, owner, stop
                                        ),
                                        claim["cycle"]["id"],
                                    )
                                )
                            elif claim := repository.claim("runner", owner):
                                futures.append(
                                    (
                                        pool.submit(
                                            verify_work, sandbox, repository, claim, owner, stop
                                        ),
                                        claim["job"]["id"],
                                    )
                                )
                except Exception:
                    logging.warning("Runner queue unavailable; ownership remains fenced")
                stop.wait(0.25)
    finally:
        sandbox.cleanup()
        engine.dispose()
        os.close(descriptor)


if __name__ == "__main__":
    main()
