import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from devloop.agents.development import Development, Review, apply_changes, source_path
from devloop.integrations.codex import Codex
from devloop.integrations.common import ConnectionFailure
from devloop.integrations.secrets import PrivateStore


@pytest.mark.parametrize(
    "path",
    [
        "../escape.js",
        "/absolute.js",
        ".github/workflows/test.yml",
        "sub/.git/config",
        "_devloop/health.json",
        "server.py",
        "node_modules/a.js",
        "a\\b.js",
        "a//b.js",
    ],
)
def test_static_changes_cannot_escape_or_modify_execution_policy(path):
    with pytest.raises(ValueError):
        source_path(path)


def test_candidate_requires_tests_preserves_contents_and_rejects_bad_deletions():
    content = "  <h1> Mowing </h1>\n"
    changes = Development(
        summary="Game",
        files=[
            {"path": "index.html", "content": content},
            {"path": "game.test.mjs", "content": "import test from 'node:test';\n"},
        ],
    )
    candidate = apply_changes({}, changes)
    assert candidate["index.html"] == content
    with pytest.raises(ValueError, match="actual change"):
        apply_changes(candidate, changes)
    with pytest.raises(ValueError, match="absent"):
        apply_changes(
            candidate, Development(summary="Remove", files=[{"path": "absent.js", "content": None}])
        )
    with pytest.raises(ValueError, match="test file"):
        apply_changes(
            {}, Development(summary="Incomplete", files=[{"path": "index.html", "content": "hi"}])
        )
    with pytest.raises(ValidationError, match="unresolved"):
        Review(passed=True, summary="Approve", findings=["Unfixed regression"])


def test_live_codex_structured_turn_usage_and_tool_rejection(tmp_path):
    executable = tmp_path / "synthetic-codex"
    shutil.copyfile(Path(__file__).parent / "fixtures/codex-protocol.py", executable)
    executable.chmod(0o700)
    store = PrivateStore(tmp_path / "credentials")
    home = store.path("codex-home")
    home.mkdir()
    (home / "signed-in").touch()
    adapter = Codex(store, str(executable))
    usage = []
    progress = SimpleNamespace(check=lambda: None, model_usage=usage.append)
    valid = {
        "summary": "Plan the first playable garden",
        "success_criteria": ["Player can mow"],
        "constraints": [],
    }

    def generate(
        output=valid, tokens=50, tool=False, budget=100, role="plan", context=None, **stream
    ):
        (home / "live-output.json").write_text(
            json.dumps({"output": output, "tokens": tokens, "tool": tool, **stream})
        )
        return adapter.generate(
            role,
            "Plan",
            context or {"objective": "Mowing game"},
            "synthetic-model",
            budget,
            progress,
        )

    result = generate()
    assert result["result"] == valid
    assert result["tokens"] == 50 and usage == [50]
    with pytest.raises(ConnectionFailure, match="budget"):
        generate(tokens=101)
    assert usage[-1] == 101
    with pytest.raises(ConnectionFailure, match="usage"):
        generate(tokens=0)
    with pytest.raises(ConnectionFailure, match="invalid role"):
        generate(output={"authorization": "Deploy anything"})
    with pytest.raises(ConnectionFailure, match="tool action"):
        generate(tool=True)

    # More than the old event and setup-byte limits, with only one final answer.
    result = generate(deltas=6000)
    assert result["result"] == valid and result["tokens"] == 50
    with pytest.raises(ConnectionFailure, match="budget"):
        generate(deltas=6000, tokens=101)
    assert usage[-1] == 101
    with pytest.raises(ConnectionFailure, match="tool action"):
        generate(deltas=6000, tool=True)
    with pytest.raises(ConnectionFailure, match="unsupported action"):
        generate(deltas=6000, request=True)
    with pytest.raises(ConnectionFailure, match="protocol response limit"):
        generate(deltas=6000, fragment_size=4000)

    from test_visual_evidence import CAPTURE

    result = generate(
        output={"passed": True, "summary": "Synthetic visual review", "findings": []},
        role="review",
        context={"review_images": [CAPTURE]},
        expect_images=[CAPTURE["image"]],
    )
    assert result["result"]["passed"]
    with pytest.raises(ConnectionFailure, match="inline review evidence"):
        generate(
            role="review",
            context={"review_images": [{"capture": "bad", "image": "https://example.com"}]},
        )
    with pytest.raises(ConnectionFailure, match="inline review evidence"):
        generate(context={"review_images": [CAPTURE]})
