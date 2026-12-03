import json
import os
from threading import Event
from uuid import uuid4

import pytest

from devloop.execution.docker import DockerRunner
from devloop.workflow.development import digest

pytestmark = pytest.mark.integration


def test_real_javascript_browser_checks_are_isolated_and_fail_on_regression():
    image = os.environ.get("DEVLOOP_RUNNER_IMAGE")
    if not image:
        pytest.skip("Run make integration with its isolated image")
    runner = DockerRunner(image, "static-integration-" + str(uuid4()))
    stop = Event()
    runner.verify_isolation(stop, static=True)
    files = {
        "index.html": '<!doctype html><meta name="viewport" content="width=device-width">'
        "<title>Synthetic mowing</title><main><button>Play</button></main>"
        '<script type="module" src="game.mjs"></script>',
        "game.mjs": "export const mow = (grass) => Math.max(0, grass - 1);",
        "game.test.mjs": "import test from 'node:test';import assert from 'node:assert/strict';"
        "import {mow} from './game.mjs';test('mowing clears grass without going negative',()=>{"
        "assert.equal(mow(2),1);assert.equal(mow(0),0);});",
    }
    for broken in (False, True):
        if broken:
            files["game.mjs"] = "export const mow = (grass) => grass;"
        identity = str(uuid4())
        try:
            result = json.loads(
                runner.execute(
                    identity,
                    {"role": "static", "files": files, "source_digest": digest(files)},
                    lambda: True,
                    stop,
                )
            )
            assert result["passed"] is (not broken), result
            assert result["source_digest"] == digest(files)
            assert result["browser_passed"], result
            assert len(result["screenshots"]) == 3
            assert result["tests_passed"] == (0 if broken else 1)
        finally:
            runner.remove(identity)
