"""Shared bounded connection-job consumer used by connector and publisher."""

import logging
import time

from devloop.integrations.common import Cancelled, ConnectionFailure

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

    def checkpoint_creation(self):
        self.check()
        if not self.repository.source_checkpoint(self.job["id"], self.owner):
            raise Cancelled()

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
