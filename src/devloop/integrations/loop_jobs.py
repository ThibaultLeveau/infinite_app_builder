"Consumer lifecycle: renew ownership during long work and keep usage as accounting."

import logging
import time
from uuid import uuid4

from devloop.integrations.codex import CodexTransientFailure
from devloop.integrations.common import Cancelled, ConnectionFailure


class Progress:
    def __init__(self, repository, claim, owner, stop):
        self.repository, self.claim, self.owner, self.stop = repository, claim, owner, stop
        self.identity, self.generation = claim["job"]["id"], claim["job"]["generation"]
        self.last = 0

    def update(self, **values):
        if self.stop.is_set() or not self.repository.progress(
            self.identity, self.owner, self.generation, **values
        ):
            raise Cancelled()
        self.last = time.monotonic()

    def check(self):
        if self.stop.is_set():
            raise Cancelled()
        if time.monotonic() - self.last >= 1:
            self.update()

    def save(self, checkpoint):
        self.update(checkpoint=checkpoint)

    def model_usage(self, tokens, thread=None):
        self.update(tokens=tokens, usage_thread=thread)

    def tool(self, tool, arguments, key=None):
        self.check()
        call = self.repository.tool_request(
            self.identity, self.owner, self.generation, key or str(uuid4()), tool, arguments
        )
        if call is None:
            raise Cancelled()
        while call["state"] not in ("completed", "cancelled"):
            self.check()
            self.stop.wait(0.25)
            call = self.repository.tool_result(call["id"])
        return call["result"]


def perform(provider, repository, claim, owner, stop):
    progress = Progress(repository, claim, owner, stop)
    args = claim["job"]["id"], owner, claim["job"]["generation"]
    try:
        output = provider.run(claim, progress)
        repository.finish(*args, output=output)
    except Cancelled:
        repository.finish(*args, cancelled=True)
    except CodexTransientFailure:
        repository.finish(*args, retry=True)
    except ConnectionFailure as error:
        repository.finish(*args, error=str(error))
    except Exception:
        logging.exception("Loop operation failed", exc_info=False)
        repository.finish(
            *args, error="The operation was interrupted. Start again to resume the saved work."
        )
