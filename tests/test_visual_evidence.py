import base64
import json
import struct

import pytest

from devloop.execution.evidence import image_metadata, tap_evidence, validate_images

PNG = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJ"
    "AAAADUlEQVQIHWP4z8DwHwAFgAI/ScLbtAAAAABJRU5ErkJggg=="
)
CAPTURE = {"capture": "Capture synthétique — test", "image": "data:image/png;base64," + PNG}


def test_images_leave_tap_before_truncation_and_keep_failure_evidence():
    text = "not ok 1 - regression\n  error: actual differs\n# " + json.dumps(CAPTURE)
    text += "\n# tests 1\n# pass 0\n# fail 1\n"
    output, images = tap_evidence(text)
    assert "regression" in output and "actual differs" in output and "# fail 1" in output
    assert PNG not in output
    assert images[0]["image"] == CAPTURE["image"]
    assert images[0]["width"] == images[0]["height"] == 1
    assert "image" not in image_metadata(images)[0]
    assert validate_images(images) == images


def test_french_capture_labels_are_preserved_and_invalid_diagnostics_are_actionable(monkeypatch):
    from types import SimpleNamespace

    from devloop.execution.static_job import command

    name = "Commandes SVG et progression à 100 % — 320px"
    capture = {**CAPTURE, "capture": name}
    output, images = tap_evidence("# " + json.dumps(capture, ensure_ascii=False))
    assert images[0]["capture"] == name and name in output
    for label in ("", "  ", "x" * 101, "label\nforged", "nul\x00", "delete\x7f"):
        with pytest.raises(ValueError, match="capture name"):
            validate_images([{**CAPTURE, "capture": label}])
    monkeypatch.setattr(
        "devloop.execution.static_job.subprocess.run",
        lambda *args, **kwargs: SimpleNamespace(
            stdout="# " + json.dumps({**CAPTURE, "capture": ""}), stderr="", returncode=0
        ),
    )
    result = command(["synthetic"], "Synthetic image diagnostic", evidence="tap")
    assert result["exit_code"] == 1
    assert result["output"] == "Invalid visual evidence: Invalid capture name"


def test_long_reports_preserve_first_failure_final_totals_and_separate_images(monkeypatch):
    from types import SimpleNamespace

    from devloop.execution.static_job import command

    output = "TAP version 13\nnot ok 1 - browser startup\n  error: shader compilation failed\n"
    output += "# " + json.dumps(CAPTURE) + "\n"
    output += "ok - later successful check\n" * 400
    output += "# tests 401\n# pass 400\n# fail 1\n"
    monkeypatch.setattr(
        "devloop.execution.static_job.subprocess.run",
        lambda *args, **kwargs: SimpleNamespace(stdout=output, stderr="", returncode=1),
    )
    result = command(["synthetic"], "Long failing report", evidence="tap")
    assert result["exit_code"] == 1
    assert len(result["output"]) <= 6000
    assert "not ok 1 - browser startup" in result["output"]
    assert "shader compilation failed" in result["output"]
    assert "[Middle of output omitted]" in result["output"]
    assert result["output"].endswith("# pass 400\n# fail 1")
    assert PNG not in result["output"]
    assert result["images"][0]["image"] == CAPTURE["image"]


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/image.png",
        "file:///secret",
        "data:image/svg+xml;base64,abc",
        "data:image/png;base64,!",
        "data:image/png;base64,YQ==",
    ],
)
def test_external_urls_unsupported_types_and_invalid_images_are_rejected(url):
    with pytest.raises(ValueError):
        validate_images([{**CAPTURE, "image": url}])


def test_capture_count_bytes_dimensions_and_total_are_bounded():
    with pytest.raises(ValueError, match="12 images"):
        validate_images([CAPTURE] * 13)
    with pytest.raises(ValueError, match="128 KiB"):
        validate_images([{**CAPTURE, "image": "x" * 180000}])
    data = base64.b64decode(PNG)
    data = data[:16] + struct.pack(">II", 100000, 100000) + data[24:]
    with pytest.raises(ValueError, match="dimensions"):
        validate_images(
            [{**CAPTURE, "image": "data:image/png;base64," + base64.b64encode(data).decode()}]
        )
    large = base64.b64decode(PNG) + b"x" * 110000
    item = {**CAPTURE, "image": "data:image/png;base64," + base64.b64encode(large).decode()}
    with pytest.raises(ValueError, match="512 KiB"):
        validate_images([item] * 5)
    with pytest.raises(ValueError, match="diagnostic"):
        tap_evidence('# {"image":"' + "x" * 180000 + '"}')


def test_review_image_context_is_not_repeated_in_text_or_sent_to_other_roles():
    from devloop.workflow.development import model_context

    cycle = {
        "objective": "Synthetic",
        "instruction": "",
        "template_id": "quality_tests",
        "stage": "review",
        "context": {"verify": {"images": [CAPTURE], "passed": True}},
    }
    model = model_context(cycle)
    assert model["review_images"] == [CAPTURE]
    assert "image" not in model["verification"]["screenshots"][0]
    assert "images" not in model["verification"]
    cycle["stage"] = "develop"
    assert model_context(cycle)["review_images"] == []
    assert cycle["context"]["verify"]["images"] == [CAPTURE]


@pytest.mark.parametrize("partial_capture", [True, False])
def test_timeout_preserves_bounded_test_failures_without_accepting_partial_images(
    monkeypatch, partial_capture
):
    import subprocess

    from devloop.execution.static_job import command

    output = "not ok 1 - keyboard regression\n"
    output += (
        '# {"image":"data:image/png;base64,' + PNG + ('"}' if not partial_capture else "") + "\n"
    )
    output += "ok - more checks\n" * 1000 + "# Subtest: slow movement journey"

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(
            args[0], 30, output=output.encode(), stderr=b"shutdown interrupted"
        )

    monkeypatch.setattr("devloop.execution.static_job.subprocess.run", timeout)
    result = command(["synthetic"], "Timed out test", evidence="tap")
    assert result["exit_code"] == 124
    assert "keyboard regression" in result["output"] and "slow movement" in result["output"]
    assert "shutdown interrupted" in result["output"]
    assert len(result["output"]) <= 6000 and PNG not in result["output"]
    assert not result.get("images")


def test_mutated_candidate_reports_paths_and_binary_damage_without_running_target_code(
    monkeypatch, tmp_path
):
    from pathlib import Path

    from devloop.execution import static_job

    files = {"index.html": "<main>Game</main>", "game.test.mjs": "synthetic"}

    def path(value):
        return tmp_path if value == "/work" else Path(value)

    def check(args, name, *positional, **kwargs):
        if name == "Node behavioral tests":
            (tmp_path / "index.html").write_bytes(b"\xff")
            (tmp_path / "scratch.txt").write_text("temporary test file")
        return {"name": name, "exit_code": 0, "output": "# pass 1"}

    monkeypatch.setattr(static_job, "Path", path)
    monkeypatch.setattr(static_job, "command", check)
    result = static_job.verify({"files": files, "source_digest": static_job.digest(files)})
    assert result["passed"] is False
    failure = result["checks"][-1]
    assert failure["exit_code"] == 1
    assert "Changed or missing files: index.html" in failure["output"]
    assert "Added files: scratch.txt" in failure["output"]


def test_middle_failures_survive_noisy_logs_and_capture_errors(monkeypatch):
    from types import SimpleNamespace

    from devloop.execution.static_job import command

    failure = (
        "not ok 41 - recovery path\n  ---\n  location: game.test.mjs:90:1\n"
        "  error: blocked destination\n  expected: true\n  actual: false\n  ...\n"
    )
    nested = (
        "    not ok 2 - native touch\n      ---\n      error: control stayed pressed\n      ...\n"
    )
    output = "ok 1 - initial\n" * 1000 + failure + nested + "ok 42 - later\n" * 1000
    output += "# tests 44\n# pass 42\n# fail 2\n"
    monkeypatch.setattr(
        "devloop.execution.static_job.subprocess.run",
        lambda *args, **kwargs: SimpleNamespace(stdout=output, stderr="", returncode=1),
    )
    result = command(["synthetic"], "Node", evidence="tap")
    assert "recovery path" not in result["output"]  # Head/tail alone would lose both.
    assert len(result["failures"]) == 2 and result["failures_omitted"] == 0
    assert "game.test.mjs:90:1" in result["failures"][0]
    assert "expected: true" in result["failures"][0]
    assert "control stayed pressed" in result["failures"][1]
    output += '# {"capture":"invalid","image":"not an image"}'
    invalid = command(["synthetic"], "Node", evidence="tap")
    assert invalid["exit_code"] == 1 and invalid["failures"] == result["failures"]
    assert "Invalid visual evidence" in invalid["output"]


def test_failure_extraction_is_bounded_and_timeout_keeps_middle_errors(monkeypatch):
    import subprocess

    from devloop.execution.evidence import tap_failures
    from devloop.execution.static_job import command

    text = "ok 1 - noise\n" * 1000
    for number in range(25):
        text += f"not ok {number + 2} - regression {number}\n  error: actual differs\n"
        text += "  detail: " + "x" * 4000 + "\n"
        text += '# {"image":"data:image/png;base64,' + PNG + '"}\n'
    text += "ok 99 - noise\n" * 1000
    failures = tap_failures(text)
    assert len(failures["failures"]) == 20 and failures["failures_omitted"] == 5
    assert all(len(item) <= 2400 for item in failures["failures"])
    assert PNG not in str(failures)

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(args[0], 180, output=text.encode())

    monkeypatch.setattr("devloop.execution.static_job.subprocess.run", timeout)
    result = command(["synthetic"], "Node", evidence="tap")
    assert result["exit_code"] == 124 and not result.get("images")
    assert result["failures"] == failures["failures"]
    assert result["failures_omitted"] == 5
