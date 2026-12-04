import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from devloop.agents.development import Development, Plan, Review, apply_changes, source_path
from devloop.integrations.codex import Codex, structured_output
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


def test_exact_edits_apply_in_order_and_preserve_unrelated_source():
    source = {"index.html": "<main>Old</main>", "game.test.mjs": "test", "keep.txt": "kept"}
    changes = Development.model_validate(
        {
            "summary": "Small repair",
            "files": [
                {
                    "path": "index.html",
                    "content": None,
                    "edits": [
                        {"before": "Old", "after": "New"},
                        {"before": "New", "after": "Play"},
                    ],
                }
            ],
        }
    )
    candidate = apply_changes(source, changes)
    assert candidate == {**source, "index.html": "<main>Play</main>"}
    assert source["index.html"] == "<main>Old</main>"


@pytest.mark.parametrize("before,after", [("missing", "new"), ("aa", "new"), ("aaa", "é" * 32769)])
def test_exact_edits_reject_stale_ambiguous_overlapping_or_oversized_results_atomically(
    before, after
):
    source = {"index.html": "aaa", "game.test.mjs": "test"}
    changes = Development.model_validate(
        {
            "summary": "Rejected repair",
            "files": [
                {"path": "game.test.mjs", "content": "changed"},
                {
                    "path": "index.html",
                    "content": None,
                    "edits": [{"before": before, "after": after}],
                },
            ],
        }
    )
    with pytest.raises(ValueError):
        apply_changes(source, changes)
    assert source == {"index.html": "aaa", "game.test.mjs": "test"}


def test_exact_edit_contract_rejects_mixed_modes_empty_anchors_and_missing_files():
    schema = Development.model_json_schema()
    for definition in [schema, *schema["$defs"].values()]:
        assert set(definition["required"]) == set(definition["properties"])
        assert definition["additionalProperties"] is False

    def change(**overrides):
        return Development.model_validate(
            {
                "summary": "Repair",
                "files": [
                    {
                        "path": "missing.mjs",
                        "content": None,
                        "edits": [{"before": "old", "after": "new"}],
                        **overrides,
                    }
                ],
            }
        )

    with pytest.raises(ValueError, match="absent"):
        apply_changes({}, change())
    with pytest.raises(ValueError, match="either"):
        change(content="full replacement")
    with pytest.raises(ValueError):
        change(edits=[{"before": "", "after": "new"}])
    with pytest.raises(ValueError, match="240 KB"):
        change(edits=[{"before": "x" * 64000, "after": "y" * 64000}] * 2)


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
        output=valid,
        tokens=50,
        tool=False,
        budget=100,
        role="plan",
        context=None,
        effort=None,
        model="synthetic-model",
        **stream,
    ):
        (home / "live-output.json").write_text(
            json.dumps({"output": output, "tokens": tokens, "tool": tool, **stream})
        )
        return adapter.generate(
            role,
            "Plan",
            context or {"objective": "Mowing game"},
            model,
            budget,
            progress,
            reasoning_effort=effort,
        )

    result = generate()
    assert result["result"] == valid
    assert result["tokens"] == 50 and usage == [50]
    assert result["reasoning_effort"] == "low"
    assert (
        generate(default_effort="medium", expected_effort="medium")["reasoning_effort"] == "medium"
    )
    assert generate(efforts=["medium"], expected_effort=None)["reasoning_effort"] is None
    assert generate(omit_efforts=True, expected_effort=None)["reasoning_effort"] is None
    assert (
        generate(
            effort="xhigh", efforts=["low", "xhigh"], expected_effort="xhigh", budget=1_000_000
        )["reasoning_effort"]
        == "xhigh"
    )
    with pytest.raises(ConnectionFailure, match="reasoning effort is not supported"):
        generate(effort="xhigh", expected_effort="must-not-start")
    with pytest.raises(ConnectionFailure, match="reasoning effort is not supported"):
        generate(effort="xhigh", omit_efforts=True, expected_effort="must-not-start")
    with pytest.raises(ConnectionFailure, match="model is no longer available"):
        generate(model="unavailable-model", expected_effort="must-not-start")
    with pytest.raises(ConnectionFailure, match="budget"):
        generate(budget=1_000_001)
    assert (
        generate(answer_items=[{"phase": "partial_answer", "text": json.dumps(valid)}])["result"]
        == valid
    )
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


def test_three_codex_processes_share_controlled_configuration_without_truncation(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    executable = tmp_path / "synthetic-codex"
    shutil.copyfile(Path(__file__).parent / "fixtures/codex-protocol.py", executable)
    executable.chmod(0o700)
    store = PrivateStore(tmp_path / "credentials")
    home = store.path("codex-home")
    home.mkdir()
    (home / "signed-in").touch()
    valid = {"summary": "Concurrent plan", "success_criteria": ["Play"], "constraints": []}
    (home / "live-output.json").write_text(json.dumps({"output": valid, "tokens": 50}))
    adapter = Codex(store, str(executable))
    barrier = Barrier(3)

    def generate(_):
        # Every invocation reaches token accounting before any can finish.
        progress = SimpleNamespace(
            check=lambda: None, model_usage=lambda _: barrier.wait(timeout=10)
        )
        return adapter.generate(
            "plan", "Plan", {"objective": "Mowing"}, "synthetic-model", 100, progress
        )

    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(generate, range(3)))
    assert all(result["result"] == valid for result in results)
    assert 'approval_policy = "never"' in (home / "config.toml").read_text()


def test_codex_child_holds_service_lock_until_process_cleanup(tmp_path):
    import fcntl

    executable = tmp_path / "synthetic-codex"
    shutil.copyfile(Path(__file__).parent / "fixtures/codex-protocol.py", executable)
    executable.chmod(0o700)
    store = PrivateStore(tmp_path / "credentials")
    lock_path = store.path("service.lock")
    parent = lock_path.open("a")
    fcntl.flock(parent, fcntl.LOCK_EX | fcntl.LOCK_NB)
    adapter = Codex(store, str(executable))
    adapter.service_lock_fd = parent.fileno()
    try:
        with adapter.client(SimpleNamespace(check=lambda: None)):
            parent.close()  # Simulate loss of the parent descriptor while the child survives.
            with lock_path.open("a") as replacement:
                with pytest.raises(BlockingIOError):
                    fcntl.flock(replacement, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with lock_path.open("a") as replacement:
            fcntl.flock(replacement, fcntl.LOCK_EX | fcntl.LOCK_NB)
    finally:
        parent.close()


def answer_event(text, phase=None, *, turn="turn", thread="thread"):
    return {
        "method": "item/completed",
        "params": {
            "threadId": thread,
            "turnId": turn,
            "item": {"type": "agentMessage", "phase": phase, "text": text},
        },
    }


def test_complete_answers_accept_stable_phases_without_using_commentary_or_other_turns():
    value = {"summary": "Synthetic plan", "success_criteria": ["Play"], "constraints": []}
    text = json.dumps(value)
    cases = [
        [answer_event(text)],
        [answer_event(text, "partial_answer")],
        [answer_event(text[:20], "partial_answer"), answer_event(text[20:], "partial_answer")],
        [answer_event(text[:20], "partial_answer"), answer_event(text[20:], "final_answer")],
        [answer_event(text[:20], "partial_answer"), answer_event(text[20:])],
        [answer_event("Earlier stable answer", "partial_answer"), answer_event(text)],
        [
            answer_event("Untrusted commentary", "commentary"),
            answer_event("Earlier stable answer", "partial_answer"),
            answer_event("Legacy progress"),
            answer_event(text, "final_answer"),
            answer_event("Foreign answer", "final_answer", turn="other"),
            answer_event("Foreign thread", "final_answer", thread="other"),
        ],
    ]
    for events in cases:
        assert structured_output(events, Plan, "thread", "turn") == value


def test_ambiguous_incomplete_and_oversized_answers_fail_without_exposing_provider_text():
    text = json.dumps({"summary": "Plan", "success_criteria": ["Play"], "constraints": []})
    cases = [
        (
            [
                answer_event(text, "final_answer"),
                answer_event(text.replace("Plan", "Other"), "final_answer"),
            ],
            "conflicting role answers",
        ),
        (
            [answer_event(text), answer_event(text.replace("Plan", "Other"))],
            "conflicting role answers",
        ),
        ([answer_event(text, "commentary")], "without a role answer"),
        ([answer_event(text[:20], "partial_answer")], "invalid role output"),
        ([answer_event("private-provider-text" + "x" * 300_000, "final_answer")], "oversized"),
        ([answer_event(None, "final_answer")], "non-text"),
    ]
    for events, reason in cases:
        with pytest.raises(ConnectionFailure, match=reason) as failure:
            structured_output(events, Plan, "thread", "turn")
        assert "private-provider-text" not in str(failure.value)


@pytest.mark.parametrize("mode", ["stall", "disconnect"])
def test_codex_transient_stream_failure_keeps_usage_without_requesting_sign_in(tmp_path, mode):
    from devloop.integrations.codex import CodexTransientFailure

    executable = tmp_path / "synthetic-codex"
    shutil.copyfile(Path(__file__).parent / "fixtures/codex-protocol.py", executable)
    executable.chmod(0o700)
    store = PrivateStore(tmp_path / "credentials")
    home = store.path("codex-home")
    home.mkdir()
    (home / "signed-in").touch()
    (home / "live-output.json").write_text(json.dumps({mode: True, "tokens": 21}))
    usage = []
    with pytest.raises(CodexTransientFailure) as caught:
        Codex(store, str(executable)).generate(
            "plan",
            "Plan",
            {},
            "synthetic-model",
            100,
            SimpleNamespace(check=lambda: None, model_usage=usage.append),
            timeout_seconds=0.1,
        )
    assert usage == [21]
    assert "account" not in str(caught.value) and "sign-in" not in str(caught.value)


@pytest.mark.parametrize(
    "info,retryable,message",
    [
        ({"httpConnectionFailed": {"httpStatusCode": 503}}, True, "temporarily unavailable"),
        ({"httpConnectionFailed": {"httpStatusCode": 401}}, False, "did not complete"),
        ({"httpConnectionFailed": {"httpStatusCode": 429}}, False, "did not complete"),
        ("serverOverloaded", True, "temporarily unavailable"),
        ("internalServerError", True, "temporarily unavailable"),
        ("rateLimitExceeded", True, "temporarily unavailable"),
        (
            {"responseStreamConnectionFailed": {"httpStatusCode": None}},
            True,
            "temporarily unavailable",
        ),
        ({"responseStreamDisconnected": {"httpStatusCode": None}}, True, "temporarily unavailable"),
        (
            {"responseTooManyFailedAttempts": {"httpStatusCode": 503}},
            True,
            "temporarily unavailable",
        ),
        ({"responseTooManyFailedAttempts": {"httpStatusCode": None}}, False, "did not complete"),
        ({"responseStreamDisconnected": {"httpStatusCode": 401}}, False, "did not complete"),
        ({"responseStreamConnectionFailed": {"httpStatusCode": 429}}, False, "did not complete"),
        ("unauthorized", False, "Reconnect"),
        ("usageLimitExceeded", False, "usage is exhausted"),
        ("contextWindowExceeded", False, "did not complete"),
        (None, False, "did not complete"),
    ],
)
def test_codex_failed_turn_classifies_codes_without_leaking_provider_text(
    tmp_path, info, retryable, message
):
    from devloop.integrations.codex import CodexTransientFailure

    executable = tmp_path / "synthetic-codex"
    shutil.copyfile(Path(__file__).parent / "fixtures/codex-protocol.py", executable)
    executable.chmod(0o700)
    store = PrivateStore(tmp_path / "credentials")
    home = store.path("codex-home")
    home.mkdir()
    (home / "signed-in").touch()
    (home / "live-output.json").write_text(
        json.dumps(
            {
                "failed": True,
                "tokens": 21,
                "output": {},
                "turn_error": {"codexErrorInfo": info, "message": "private provider output"},
            }
        )
    )
    with pytest.raises(ConnectionFailure, match=message) as caught:
        Codex(store, str(executable)).generate(
            "plan",
            "Plan",
            {},
            "synthetic-model",
            100,
            SimpleNamespace(check=lambda: None),
        )
    assert isinstance(caught.value, CodexTransientFailure) is retryable
    assert "private provider output" not in str(caught.value)


@pytest.mark.parametrize("cancel", [False, True])
def test_disabled_codex_timeout_accepts_delayed_response_but_still_checks_progress(
    tmp_path, monkeypatch, cancel
):
    import time

    from devloop.integrations.codex import RPC
    from devloop.integrations.common import Cancelled

    executable = tmp_path / "synthetic-codex"
    shutil.copyfile(Path(__file__).parent / "fixtures/codex-protocol.py", executable)
    executable.chmod(0o700)
    store = PrivateStore(tmp_path / "credentials")
    home = store.path("codex-home")
    home.mkdir()
    (home / "signed-in").touch()
    output = {"summary": "Delayed plan", "success_criteria": ["Play"], "constraints": []}
    (home / "live-output.json").write_text(
        json.dumps({"tokens": 21, "delay_seconds": 0.7, "output": output})
    )
    usage, deadlines = [], []
    receive = RPC.receive

    def record_deadline(self, deadline):
        deadlines.append(deadline)
        return receive(self, deadline)

    monkeypatch.setattr(RPC, "receive", record_deadline)
    started = time.monotonic()

    def check():
        if cancel and usage and time.monotonic() - started > 0.1:
            # Progress uses this same cancellation path for stop, lost ownership,
            # connection changes, cycle deadline and token allocation exhaustion.
            raise Cancelled()

    def generate():
        return Codex(store, str(executable)).generate(
            "plan",
            "Plan",
            {},
            "synthetic-model",
            100,
            SimpleNamespace(check=check, model_usage=usage.append),
        )

    if cancel:
        with pytest.raises(Cancelled):
            generate()
    else:
        assert generate()["result"] == output
    assert usage == [21]
    assert None in deadlines  # Development has no per-turn deadline by default.
    assert any(value is not None for value in deadlines)  # Setup RPCs stay bounded.


@pytest.mark.parametrize("phase", [None, "partial_answer", "final_answer"])
def test_answer_delivery_duplicates_and_splits_resolve_to_one_valid_output(phase):
    value = {"summary": "Synthetic plan", "success_criteria": ["Play"], "constraints": []}
    text = json.dumps(value)
    repeated = answer_event(text[:20], phase)
    repeated["params"]["item"]["id"] = "first-fragment"
    cases = [
        [answer_event(text, phase), answer_event(text, phase)],
        [answer_event(text, phase), answer_event(json.dumps(value, indent=2), phase)],
        [answer_event(text[:20], phase), answer_event(text[20:], phase)],
        [repeated, repeated, answer_event(text[20:], phase)],
        [answer_event("Preparing the requested answer.", phase), answer_event(text, phase)],
    ]
    for events in cases:
        assert structured_output(events, Plan, "thread", "turn") == value


def test_invalid_terminal_answer_does_not_fall_back_to_earlier_valid_proposal():
    from devloop.integrations.codex import CodexResponseFailure

    text = json.dumps({"summary": "Plan", "success_criteria": ["Play"], "constraints": []})
    with pytest.raises(CodexResponseFailure, match="invalid role output"):
        structured_output(
            [answer_event(text, "final_answer"), answer_event("incomplete", "final_answer")],
            Plan,
            "thread",
            "turn",
        )


def test_completed_item_identity_conflict_is_a_protocol_failure():
    from devloop.integrations.codex import CodexTransientFailure

    first = answer_event('{"summary": "First"}', "final_answer")
    second = answer_event('{"summary": "Second"}', "final_answer")
    first["params"]["item"]["id"] = second["params"]["item"]["id"] = "same-item"
    with pytest.raises(ConnectionFailure, match="conflicting completed item") as caught:
        structured_output([first, second], Plan, "thread", "turn")
    assert not isinstance(caught.value, CodexTransientFailure)


@pytest.fixture
def protocol_provider(tmp_path):
    executable = tmp_path / "synthetic-codex"
    shutil.copyfile(Path(__file__).parent / "fixtures/codex-protocol.py", executable)
    executable.chmod(0o700)
    store = PrivateStore(tmp_path / "credentials")
    home = store.path("codex-home")
    home.mkdir()
    (home / "signed-in").touch()
    value = {"summary": "Synthetic plan", "success_criteria": ["Play"], "constraints": []}
    usage = []
    adapter = Codex(store, str(executable))

    def generate(*, check=lambda: None, **stream):
        (home / "live-output.json").write_text(
            json.dumps({"output": value, "tokens": 21, **stream})
        )
        return adapter.generate(
            "plan",
            "Plan",
            {},
            "synthetic-model",
            100,
            SimpleNamespace(check=check, model_usage=usage.append),
        )

    return generate, value, usage, adapter, home


def test_protocol_waits_for_matching_completion_and_ignores_foreign_usage(protocol_provider):
    generate, value, usage, _, _ = protocol_provider
    notifications = [
        {
            "method": "turn/completed",
            "params": {
                "threadId": "other-thread",
                "turn": {
                    "id": "synthetic-turn",
                    "status": "failed",
                },
            },
        },
        {
            "method": "turn/completed",
            "params": {
                "threadId": "synthetic-thread",
                "turn": {
                    "id": "other-turn",
                    "status": "failed",
                },
            },
        },
        {
            "method": "thread/tokenUsage/updated",
            "params": {
                "threadId": "other-thread",
                "tokenUsage": {"total": {"totalTokens": 9999}},
            },
        },
        answer_event(
            "Foreign answer", "final_answer", thread="other-thread", turn="synthetic-turn"
        ),
    ]
    assert generate(notifications=notifications)["result"] == value
    assert usage == [21]


@pytest.mark.parametrize("snapshot_only", [False, True])
def test_protocol_terminal_snapshot_and_repeated_final_are_idempotent(
    protocol_provider, snapshot_only
):
    generate, value, usage, _, _ = protocol_provider
    answer = {
        "id": "answer-0",
        "type": "agentMessage",
        "phase": "final_answer",
        "text": json.dumps(value),
    }
    assert (
        generate(
            answer_items=[] if snapshot_only else [answer, answer],
            terminal_items=[answer],
        )["result"]
        == value
    )
    assert usage == [21]


@pytest.mark.parametrize("mode", ["failed", "disconnect_after_answer", "cancel"])
def test_complete_answer_does_not_authorize_an_unfinished_turn(protocol_provider, mode):
    import time

    from devloop.integrations.codex import CodexTransientFailure
    from devloop.integrations.common import Cancelled

    generate, _, usage, _, _ = protocol_provider
    started = time.monotonic()

    def check():
        if mode == "cancel" and usage and time.monotonic() - started > 0.1:
            raise Cancelled()

    if mode == "cancel":
        with pytest.raises(Cancelled):
            generate(check=check, completion_delay=0.7)
    else:
        with pytest.raises(
            CodexTransientFailure if mode == "disconnect_after_answer" else ConnectionFailure
        ):
            generate(**{mode: True})
    assert usage == [21]


def test_terminal_snapshot_cannot_hide_tool_execution(protocol_provider):
    generate, _, _, _, _ = protocol_provider
    with pytest.raises(ConnectionFailure, match="tool action"):
        generate(terminal_items=[{"id": "forbidden", "type": "commandExecution"}])


@pytest.mark.parametrize(
    "answer", [[], [{"phase": "final_answer", "text": "invalid private output"}]]
)
def test_unusable_completed_answers_are_retryable_without_leaking_text(protocol_provider, answer):
    from devloop.integrations.codex import CodexResponseFailure

    generate, _, usage, _, _ = protocol_provider
    with pytest.raises(CodexResponseFailure) as caught:
        generate(answer_items=answer)
    assert "private output" not in str(caught.value)
    assert usage == [21]


def test_connection_check_requires_the_requested_answer(protocol_provider):
    _, _, _, adapter, home = protocol_provider
    job = {"action": "test", "inputs": {}, "config": {"model": "synthetic-model"}}
    progress = SimpleNamespace(check=lambda: None)
    assert adapter.run(job, progress)["details"]["response_verified"]
    (home / "live-output.json").write_text(
        json.dumps({"answer_items": [{"text": "Unrelated response"}]})
    )
    with pytest.raises(ConnectionFailure, match="expected response"):
        adapter.run(job, progress)


@pytest.mark.parametrize("wire", [b"private provider text\n", b"[]\n", b"\xff\n"])
def test_malformed_protocol_is_sanitized_and_nonretryable(wire):
    from devloop.integrations.codex import RPC, CodexTransientFailure

    rpc = RPC.__new__(RPC)
    rpc.buffer = wire
    rpc.progress = SimpleNamespace(check=lambda: None)
    with pytest.raises(ConnectionFailure, match="invalid protocol message") as caught:
        rpc.receive(None)
    assert not isinstance(caught.value, CodexTransientFailure)
    assert "private provider text" not in str(caught.value)


def test_broken_protocol_write_is_retryable():
    from devloop.integrations.codex import RPC, CodexTransientFailure

    def write(_):
        raise BrokenPipeError("private error")

    rpc = RPC.__new__(RPC)
    rpc.process = SimpleNamespace(stdin=SimpleNamespace(write=write))
    with pytest.raises(CodexTransientFailure, match="stream stopped") as caught:
        rpc.send({"id": 1, "method": "turn/start"})
    assert "private error" not in str(caught.value)


@pytest.mark.parametrize("phase", [None, "partial_answer", "final_answer"])
def test_connection_acknowledgement_accepts_split_and_repeated_items(protocol_provider, phase):
    _, _, _, adapter, home = protocol_provider
    first = {"id": "first", "phase": phase, "text": "DevLoop connection "}
    (home / "live-output.json").write_text(
        json.dumps(
            {
                "answer_items": [first, first, {"id": "last", "phase": phase, "text": "verified."}],
            }
        )
    )
    result = adapter.run(
        {"action": "test", "inputs": {}, "config": {"model": "synthetic-model"}},
        SimpleNamespace(check=lambda: None),
    )
    assert result["details"]["response_verified"]
