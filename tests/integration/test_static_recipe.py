import json
import os
from threading import Event
from uuid import uuid4

import pytest
from test_visual_evidence import CAPTURE

from devloop.execution.docker import DockerRunner
from devloop.execution.evidence import validate_images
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
        "<title>Synthetic mowing</title><main><button>Play</button>"
        '<canvas width="400" height="400" style="max-width:100%;height:auto"></canvas></main>'
        "<script>const canvas=document.querySelector('canvas'),ctx=canvas.getContext('2d');"
        "const pixels=ctx.createImageData(400,400);let seed=123456;"
        "for(let i=0;i<pixels.data.length;i++){seed^=seed<<13;seed^=seed>>>17;seed^=seed<<5;"
        "pixels.data[i]=i%4===3?255:seed&255;}ctx.putImageData(pixels,0,0);</script>"
        '<script type="module" src="game.mjs"></script>',
        "game.mjs": "export const mow = (grass) => Math.max(0, grass - 1);",
        "game.test.mjs": "import test from 'node:test';import assert from 'node:assert/strict';"
        "import {mow} from './game.mjs';test('mowing clears grass without going negative',t=>{"
        "assert.equal(mow(2),1);assert.equal(mow(0),0);"
        + f"t.diagnostic({json.dumps(json.dumps(CAPTURE))});"
        + "});",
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
            assert len(result["screenshots"]) == (3 if broken else 4)
            images = validate_images(result["images"])
            assert [i["width"] for i in images][-3:] == [320, 768, 1440]
            assert all(i["image"].startswith("data:image/jpeg;base64,") for i in images[-3:])
            if not broken:
                assert images[0]["image"] == CAPTURE["image"]
            assert "data:image" not in json.dumps(result["checks"])
            assert 128 * 1024 < len(json.dumps(result).encode()) < 1024 * 1024
            assert result["tests_passed"] == (0 if broken else 1)
        finally:
            runner.remove(identity)


def test_software_webgl_renders_inside_the_isolated_static_browser():
    image = os.environ.get("DEVLOOP_RUNNER_IMAGE")
    if not image:
        pytest.skip("Run make integration with its isolated image")
    runner = DockerRunner(image, "webgl-integration-" + str(uuid4()))
    files = {
        "index.html": '<!doctype html><meta name="viewport" content="width=device-width">'
        "<title>Synthetic WebGL</title><main><button>Play</button>"
        '<canvas width="240" height="160"></canvas></main>'
        '<script>const gl=document.querySelector("canvas").getContext("webgl");'
        'if(!gl)throw new Error("WebGL unavailable");gl.clearColor(0.1,0.6,0.2,1);'
        "gl.clear(gl.COLOR_BUFFER_BIT);const p=new Uint8Array(4);"
        "gl.readPixels(0,0,1,1,gl.RGBA,gl.UNSIGNED_BYTE,p);"
        'if(p[1]<140)throw new Error("WebGL did not render");</script>',
        "game.test.mjs": "import test from 'node:test';import assert from 'node:assert/strict';"
        "import {channel} from './color.mjs';test('clamp normalized color channels',()=>{"
        "assert.equal(channel(-1),0);assert.equal(channel(2),1);assert.equal(channel(.5),.5);});",
        "color.mjs": "export const channel=value=>Math.max(0,Math.min(1,value));",
    }
    identity = str(uuid4())
    try:
        result = json.loads(
            runner.execute(
                identity,
                {"role": "static", "files": files, "source_digest": digest(files)},
                lambda: True,
                Event(),
            )
        )
        assert result["passed"] and result["browser_passed"], result
    finally:
        runner.remove(identity)


def test_static_feature_journey_can_complete_beyond_old_thirty_second_limit():
    image = os.environ.get("DEVLOOP_RUNNER_IMAGE")
    if not image:
        pytest.skip("Run make integration with its isolated image")
    runner = DockerRunner(image, "long-feature-" + str(uuid4()))
    files = {
        "index.html": '<!doctype html><meta name="viewport" content="width=device-width">'
        "<title>Long synthetic journey</title><main><button>Play</button></main>",
        "game.test.mjs": "import test from 'node:test';import assert from 'node:assert/strict';"
        "import {setTimeout} from 'node:timers/promises';"
        "test('complete a long synthetic interaction',async()=>{"
        "const start=Date.now();await setTimeout(31000);assert(Date.now()-start>=30000);});",
    }
    identity = str(uuid4())
    try:
        result = json.loads(
            runner.execute(
                identity,
                {"role": "static", "files": files, "source_digest": digest(files)},
                lambda: True,
                Event(),
            )
        )
        assert result["passed"] and result["tests_passed"] == 1, result
        assert result["source_digest"] == digest(files)
    finally:
        runner.remove(identity)
