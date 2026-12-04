"""Fenced live work shared by existing trusted services; never used in HTTP handlers."""

import logging
import time

from devloop.integrations.codex import CodexTransientFailure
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
    result, reason, retryable = None, "", False
    try:
        progress.renew()
        if job["consumer"] == "codex":
            timeout_minutes = cycle["config"].get("codex_timeout_minutes")
            result = provider.generate(
                job["stage"],
                role_instruction(job["stage"], cycle["template_id"]),
                model_context(cycle, job.get("task")),
                cycle["config"]["model"],
                None,  # Token limits are disabled, including for legacy claims.
                progress,
                reasoning_effort=cycle["config"].get("reasoning_effort"),
                timeout_seconds=timeout_minutes * 60 if timeout_minutes is not None else None,
            )
        else:
            result = provider.run(claim, progress)
        progress.renew()
    except Cancelled:
        # The repository retains the exact fence reason (including reported usage).
        # Service shutdown has no repository fence and needs its own diagnosis.
        reason = (
            "The execution service stopped. Reconcile the interrupted stage when available."
            if stop.is_set()
            else "Stage authorization ended; inspect the saved cycle and job state."
        )
    except CodexTransientFailure as error:
        reason, retryable = str(error), True
    except ConnectionFailure as error:
        reason = str(error)
    except Exception:
        logging.warning("Development stage %s interrupted; saved checkpoints retained", job["id"])
        reason = "This stage could not be confirmed. Inspect its evidence and reconcile it."
    # Codex.client exits only after terminating the entire subprocess group.
    repository.finish(
        job["id"],
        owner,
        job["generation"],
        result,
        reason,
        cleaned=job["consumer"] == "codex",
        retryable=retryable,
    )
    if job["consumer"] == "codex":
        repository.codex_cleaned(job["id"], owner, job["generation"])
