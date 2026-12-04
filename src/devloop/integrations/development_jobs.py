"""Fenced live work shared by existing trusted services; never used in HTTP handlers."""

import logging
import time

from devloop.integrations.common import Cancelled, ConnectionFailure
from devloop.workflow.development import model_context, role_instruction


class Progress:
    def __init__(self, repository, claim, owner, stop):
        self.repository, self.claim, self.owner, self.stop = repository, claim, owner, stop
        self.job = claim["job"]
        self.last = 0

    def renew(self, **values):
        if self.stop.is_set() or not self.repository.progress(
            self.job["id"], self.owner, self.job["generation"], **values
        ):
            raise Cancelled()
        self.last = time.monotonic()

    def check(self):
        if self.stop.is_set() or time.monotonic() - self.last > 2:
            self.renew()

    def save(self, checkpoint):
        self.renew(checkpoint=checkpoint)

    def model_usage(self, tokens):
        self.renew(tokens=tokens)


def perform(provider, repository, claim, owner, stop):
    job, cycle = claim["job"], claim["cycle"]
    progress = Progress(repository, claim, owner, stop)
    result, reason = None, ""
    try:
        progress.renew()
        if job["consumer"] == "codex":
            result = provider.generate(
                job["stage"],
                role_instruction(job["stage"], cycle["template_id"]),
                model_context(cycle, job.get("task")),
                cycle["config"]["model"],
                job["token_limit"],
                progress,
            )
        else:
            result = provider.run(claim, progress)
        progress.renew()
    except Cancelled:
        reason = "Execution stopped or access changed. Reconcile the saved stage before continuing."
    except ConnectionFailure as error:
        reason = str(error)
    except Exception:
        logging.warning("Development stage %s interrupted; saved checkpoints retained", job["id"])
        reason = "This stage could not be confirmed. Inspect its evidence and reconcile it."
    repository.finish(job["id"], owner, job["generation"], result, reason)
    if job["consumer"] == "codex":
        repository.codex_cleaned(job["id"], owner, job["generation"])
