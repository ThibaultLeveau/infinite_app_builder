"""Actual Docker tool execution, browser, snapshot/recovery and cancellation."""

import os
import time
from uuid import uuid4

import pytest

from devloop.execution.docker import Sandbox
from devloop.integrations.common import Cancelled
from devloop.workflow.loop import digest

pytestmark = pytest.mark.integration


def test_isolated_tools_browser_files_recovery_and_stop():
    image = os.environ.get("DEVLOOP_RUNNER_IMAGE")
    if not image:
        pytest.skip("Run make integration")
    sandbox = Sandbox(image, "synthetic-test-" + uuid4().hex)
    identity = str(uuid4())
    try:
        sandbox.probe()
        files = {
            "index.html": "<title>Synthetic</title><main><button>Play</button></main>",
            "logic.test.mjs": "import {test} from 'node:test'; test('behavior',()=>{});",
        }
        sandbox.ensure(identity, files, lambda: None)
        result = sandbox.invoke(
            identity,
            "/opt/sandbox_command.py",
            {"command": "printf 'persisted' > notes.txt; printf 'visible output'"},
            lambda: None,
        )
        assert result["success"] and result["text"] == "visible output"
        result = sandbox.invoke(
            identity,
            "/opt/sandbox_command.py",
            {"command": 'python -c \'print("A"*200000); print("FINAL DIAGNOSTIC")\''},
            lambda: None,
        )
        assert result["text"].startswith("[Earlier output omitted]")
        assert result["text"].endswith("FINAL DIAGNOSTIC\n")
        exported = sandbox.invoke(
            identity, "/opt/sandbox_io.py", {"action": "export"}, lambda: None
        )
        assert exported["files"]["notes.txt"] == "persisted"
        sandbox.remove(identity)
        sandbox.ensure(identity, exported["files"], lambda: None)
        check = sandbox.invoke(identity, "/opt/verify.py", {}, lambda: None)
        assert check["passed"], check
        assert check["source_digest"] == digest(exported["files"])
        invalid = sandbox.invoke(
            identity,
            "/opt/sandbox_command.py",
            {"command": "ln -s /etc/passwd stolen.txt"},
            lambda: None,
        )
        assert invalid["success"]
        exported = sandbox.invoke(
            identity, "/opt/sandbox_io.py", {"action": "export"}, lambda: None
        )
        assert not exported["success"] and "Symlinks" in exported["text"]
        started = time.monotonic()

        def stop():
            if time.monotonic() - started > 0.5:
                raise Cancelled()

        with pytest.raises(Cancelled):
            sandbox.invoke(identity, "/opt/sandbox_command.py", {"command": "sleep 600"}, stop)
        assert identity not in sandbox.sessions
        assert time.monotonic() - started < 10
    finally:
        sandbox.cleanup()


def test_fresh_checks_resolve_packaged_browser_and_reject_behavior_regression():
    image = os.environ.get("DEVLOOP_RUNNER_IMAGE")
    if not image:
        pytest.skip("Run make integration")
    sandbox = Sandbox(image, "synthetic-regression-" + uuid4().hex)
    files = {
        "index.html": "<title>WebGL check</title><main><button>Play</button>"
        '<canvas width="240" height="160"></canvas></main>'
        '<script>const gl=document.querySelector("canvas").getContext("webgl");'
        'if(!gl)throw Error("WebGL unavailable");gl.clearColor(0,0.6,0,1);'
        "gl.clear(gl.COLOR_BUFFER_BIT);const p=new Uint8Array(4);"
        "gl.readPixels(0,0,1,1,gl.RGBA,gl.UNSIGNED_BYTE,p);"
        'if(p[1]<140)throw Error("No WebGL rendering");</script>',
        "logic.mjs": "export const mow=n=>Math.max(0,n-1);",
        "logic.test.mjs": "import {test} from 'node:test';import assert from 'node:assert/strict';"
        "import {chromium} from 'playwright-core';import {mow} from './logic.mjs';"
        "test('mow without negative grass',()=>{assert(chromium);"
        "assert.equal(mow(2),1);assert.equal(mow(0),0)});",
    }
    try:
        for broken in (False, True):
            if broken:
                files["logic.mjs"] = "export const mow=n=>n;"
            identity = str(uuid4())
            sandbox.ensure(identity, files, lambda: None)
            result = sandbox.invoke(identity, "/opt/verify.py", {}, lambda: None)
            assert result["passed"] is (not broken), result
            assert result["source_digest"] == digest(files)
            if broken:
                assert "mow without negative grass" in result["summary"]
            sandbox.remove(identity)
    finally:
        sandbox.cleanup()


@pytest.mark.parametrize("behavior", ["slow", "broken", "covered"])
def test_release_touch_waits_for_a_control_but_rejects_real_failures(behavior):
    image = os.environ.get("DEVLOOP_RUNNER_IMAGE")
    if not image:
        pytest.skip("Run make integration")
    sandbox = Sandbox(image, "synthetic-touch-" + uuid4().hex)
    identity = str(uuid4())
    # Space is the last keyboard input before the real mobile tap. Simulate a
    # control becoming available after the former 2s limit, without target data.
    action = {
        "slow": "button.disabled=true;setTimeout(()=>button.disabled=false,2600);",
        "broken": "button.ontouchend=()=>{throw Error('Touch handler regression')};",
        "covered": "document.querySelector('#cover').hidden=false;",
    }[behavior]
    files = {
        "index.html": "<title>Touch verification</title><main><button>Play</button></main>"
        '<div id="cover" hidden style="position:fixed;inset:0;z-index:10"></div>'
        "<script>const button=document.querySelector('button');"
        "addEventListener('keydown',event=>{if(event.code==='Space'&&innerWidth===320){"
        + action
        + "}});</script>"
    }
    try:
        sandbox.ensure(identity, files, lambda: None)
        result = sandbox.invoke(identity, "/opt/verify.py", {}, lambda: None)
        assert result["passed"] is (behavior == "slow"), result
        assert result["source_digest"] == digest(files)
        if behavior == "broken":
            assert "Touch handler regression" in result["summary"]
        elif behavior == "covered":
            assert "locator.tap" in result["summary"]
    finally:
        sandbox.cleanup()
