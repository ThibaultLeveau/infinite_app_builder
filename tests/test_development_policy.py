import pytest

from devloop.workflow.development import advance, digest


def test_release_cannot_skip_candidate_checks_or_mismatch_revision():
    candidate = {"index.html": "<main>Hello</main>", "game.test.mjs": "test"}
    context = {"candidate_digest": digest(candidate)}
    with pytest.raises(ValueError, match="different candidate"):
        advance("verify", {"source_digest": "wrong"}, context, iteration=1, max_iterations=2)
    failed = advance(
        "verify",
        {"source_digest": digest(candidate), "passed": True},
        context,
        iteration=1,
        max_iterations=2,
    )
    assert failed.next_step == "develop"
    stopped = advance(
        "verify",
        {"source_digest": digest(candidate), "passed": False},
        context,
        iteration=1,
        max_iterations=2,
        stop_on_failure=True,
    )
    assert stopped.outcome == "attention" and stopped.next_step is None
    exhausted = advance(
        "verify",
        {"source_digest": digest(candidate), "passed": False},
        context,
        iteration=2,
        max_iterations=2,
    )
    assert exhausted.outcome == "attention"
    verified = {
        "source_digest": digest(candidate),
        "passed": True,
        "checks": [{"exit_code": 0}],
        "tests_passed": 3,
        "browser_passed": True,
    }
    assert advance("verify", verified, context, iteration=1, max_iterations=2).next_step == "review"
    assert (
        advance(
            "review",
            {"passed": True, "summary": "Verified", "findings": []},
            context,
            iteration=1,
            max_iterations=2,
        ).next_step
        == "publish"
    )
    with pytest.raises(ValueError, match="verified candidate"):
        advance(
            "publish",
            {"head_sha": "a" * 40, "source_digest": "wrong", "number": 1},
            context,
            iteration=1,
            max_iterations=2,
        )
    advance(
        "publish",
        {"head_sha": "a" * 40, "source_digest": digest(candidate), "number": 1},
        context,
        iteration=1,
        max_iterations=2,
    )
    with pytest.raises(ValueError, match="PR head"):
        advance("merge", {"head_sha": "b" * 40}, context, iteration=1, max_iterations=2)
    waiting = advance(
        "merge", {"head_sha": "a" * 40, "pending": True}, context, iteration=1, max_iterations=2
    )
    assert waiting.next_step == "merge" and waiting.delay_seconds == 30
    assert (
        advance(
            "merge",
            {"head_sha": "a" * 40, "merged": True, "checks_passed": True, "merge_sha": "c" * 40},
            context,
            iteration=1,
            max_iterations=2,
        ).next_step
        == "deploy"
    )
    assert (
        advance(
            "deploy",
            {"revision": "c" * 40, "source_digest": digest(candidate), "ready": False},
            context,
            iteration=1,
            max_iterations=2,
        ).outcome
        == "attention"
    )
    assert (
        advance(
            "deploy",
            {"revision": "c" * 40, "source_digest": digest(candidate), "ready": True},
            context,
            iteration=1,
            max_iterations=2,
        ).outcome
        == "succeeded"
    )


def test_no_justified_change_finishes_idle_without_an_issue():
    result = {
        "needs_change": False,
        "title": "No useful change",
        "evidence": "Journeys satisfy the current objective",
        "objective_progress": "No outstanding gap",
        "acceptance_criteria": [],
    }
    decision = advance("analyse", result, {}, iteration=1, max_iterations=5)
    assert decision.outcome == "idle" and decision.next_step is None
