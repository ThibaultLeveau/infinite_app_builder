import pytest

from devloop.workflow.development import advance, digest, model_context


def test_review_notes_require_verified_content_and_preserve_legacy_cycles():
    from pydantic import ValidationError

    from devloop.agents.development import Review

    context = {
        "release_notes_version": 1,
        "candidate_digest": "same",
        "verify": {"source_digest": "same"},
    }
    result = {"passed": True, "summary": "The new interaction is verified", "findings": []}
    with pytest.raises(ValueError, match="describe the verified change"):
        advance("review", result, context, iteration=1, max_iterations=2)
    note = {
        "category": "feature",
        "title": "Explore a new garden",
        "summary": "A second garden adds new mowing challenges.",
        "how_to_try": "Finish the first garden and choose Next garden.",
    }
    assert (
        advance(
            "review", {**result, "release_note": note}, context, iteration=1, max_iterations=2
        ).next_step
        == "publish"
    )
    assert context["review"]["release_note"] == note
    assert "deploy" not in context  # A review note alone is not delivery evidence.
    for bad in ("", "  ", "Unverified\nclaims", "x" * 501):
        with pytest.raises(ValidationError):
            Review.model_validate({**result, "release_note": {**note, "summary": bad}})
    assert "release_note" in Review.model_json_schema()["required"]
    legacy = {key: value for key, value in context.items() if key != "release_notes_version"}
    assert advance("review", result, legacy, iteration=1, max_iterations=2).next_step == "publish"


def test_release_history_reaches_models_without_exposing_connection_configuration():
    release = {"title": "Explore a new garden", "summary": "A second garden", "number": 1}
    cycle = {
        "objective": "Mowing game",
        "instruction": "Keep the camera",
        "stage": "analyse",
        "template_id": "continuous_improvement",
        "tokens": 1234,
        "model_calls": 2,
        "deadline": "2026-01-01T10:00:00+00:00",
        "config": {"max_tokens": 3000000, "max_model_calls": 20, "credential": "private"},
        "context": {"recent_releases": [release], "previous_cycles": [{"state": "idle"}]},
    }
    actual = model_context(cycle)
    assert actual["recent_releases"] == [release]
    assert actual["cycle_budget"]["tokens_used"] == 1234
    assert "max_tokens" not in actual["cycle_budget"]
    assert "credential" not in repr(actual)


def test_review_context_preserves_full_base_across_revisions_without_connection_secrets():
    base = {"index.html": "original", "removed.txt": "deleted", "unchanged.txt": "kept"}
    context = {"source": base, "base_sha": "a" * 40, "credential": "private-context"}
    advance(
        "develop",
        {
            "summary": "First change",
            "files": [
                {"path": "index.html", "content": "first attempt"},
                {"path": "removed.txt", "content": None},
                {"path": "empty.txt", "content": ""},
                {"path": "game.test.mjs", "content": "behavioral test"},
            ],
        },
        context,
        iteration=1,
        max_iterations=3,
    )
    advance(
        "develop",
        {"summary": "Revision", "files": [{"path": "index.html", "content": "final"}]},
        context,
        iteration=2,
        max_iterations=3,
    )
    cycle = {
        "objective": "Game",
        "instruction": "Keep scope",
        "stage": "review",
        "template_id": "continuous_improvement",
        "context": context,
        "config": {"credential": "private-config"},
    }
    model = model_context(cycle)
    assert model["base_revision"] == "a" * 40
    assert model["source"]["index.html"] == "final"
    assert model["base_contents_of_changed_files"] == {
        "index.html": "original",
        "removed.txt": "deleted",
        "empty.txt": None,
        "game.test.mjs": None,
    }
    restored = dict(model["source"])
    for path, before in model["base_contents_of_changed_files"].items():
        if before is None:
            del restored[path]
        else:
            restored[path] = before
    assert restored == base
    assert "private-" not in repr(model)
    assert context["source"] == base


def test_planning_context_has_no_changes_before_a_candidate_exists():
    cycle = {
        "objective": "Game",
        "instruction": "",
        "stage": "plan",
        "template_id": "continuous_improvement",
        "context": {"source": {"README.md": "Initial"}, "base_sha": "b" * 40},
    }
    model = model_context(cycle)
    assert model["source"] == {"README.md": "Initial"}
    assert model["base_contents_of_changed_files"] == {}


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


@pytest.mark.parametrize("edits", [False, True])
def test_operator_document_is_prioritized_and_cannot_be_changed_by_a_model(edits):
    context = {
        "source": {"index.html": "game", "game.test.mjs": "test"},
        "operator_decisions": {"version": 2, "markdown": "# Decisions\nThird-person 3D"},
    }
    result = advance(
        "analyse",
        {
            "needs_change": False,
            "title": "Idle",
            "evidence": "Already working",
            "objective_progress": "Nothing pending",
            "acceptance_criteria": [],
        },
        context,
        iteration=1,
        max_iterations=2,
    )
    assert result.next_step == "issue"  # New decisions cannot be lost to idle analysis.
    with pytest.raises(ValueError, match="cannot edit"):
        advance(
            "develop",
            {
                "summary": "Override user",
                "files": [
                    {
                        "path": "DECISIONS.md",
                        "content": None if edits else "Keep 2D",
                        "edits": [{"before": "Third-person 3D", "after": "Keep 2D"}]
                        if edits
                        else [],
                    },
                ],
            },
            context,
            iteration=1,
            max_iterations=2,
        )
    advance(
        "develop",
        {"summary": "Persist decisions", "files": []},
        context,
        iteration=1,
        max_iterations=2,
    )
    assert context["candidate"]["DECISIONS.md"] == "# Decisions\nThird-person 3D"
    assert context["candidate_digest"] == digest(context["candidate"])


def test_parallel_partition_rejects_overlapping_or_excessive_assignments():
    from devloop.agents.development import Partition

    task = {"title": "Renderer", "instruction": "Implement", "paths": ["render.mjs"]}
    with pytest.raises(ValueError, match="exactly one"):
        Partition(interfaces="Shared interface", tasks=[task, task])
    with pytest.raises(ValueError, match="operator owns"):
        Partition(interfaces="Shared interface", tasks=[{**task, "paths": ["DECISIONS.md"]}])
    with pytest.raises(ValueError, match="developer limit"):
        advance(
            "partition",
            {"interfaces": "API", "tasks": [task, {**task, "paths": ["ui.mjs"]}]},
            {"parallel_developers": 1},
            iteration=1,
            max_iterations=2,
        )


def test_continued_unpublished_changes_cannot_be_discarded_by_idle_analysis():
    context = {
        "source": {"index.html": "old"},
        "candidate": {"index.html": "retained"},
        "continuation": {"cycle": 1},
    }
    result = advance(
        "analyse",
        {
            "needs_change": False,
            "title": "Idle",
            "evidence": "No change",
            "objective_progress": "Pending candidate",
            "acceptance_criteria": [],
        },
        context,
        iteration=1,
        max_iterations=2,
    )
    assert result.next_step == "issue" and context["analyse"]["needs_change"]


def test_corrections_keep_scope_and_blockers_until_review_then_publish_with_follow_ups():
    from devloop.agents.development import Review

    scope = {"title": "Playable garden", "acceptance_criteria": ["Player can mow"]}
    context = {
        "analyse": scope,
        "source": {"index.html": "old", "game.test.mjs": "test"},
        "candidate_digest": "old",
        "parallel_developers": 1,
    }
    failed = {
        "source_digest": "old",
        "passed": False,
        "checks": [{"name": "Node", "exit_code": 124, "output": "Timeout at movement"}],
    }
    assert advance("verify", failed, context, iteration=1, max_iterations=3).next_step == "develop"
    assert context["correction"]["findings"] == ["Node: Timeout at movement"]
    advance(
        "develop",
        {"summary": "Repair movement", "files": [{"path": "index.html", "content": "working"}]},
        context,
        iteration=2,
        max_iterations=3,
    )
    assert context["analyse"] == scope and context["correction"]["attempt"] == 1
    assert "verify" not in context  # Historical blockers remain, never stale passing evidence.
    checked = {
        "source_digest": context["candidate_digest"],
        "passed": True,
        "checks": [{"exit_code": 0}],
        "tests_passed": 1,
        "browser_passed": True,
    }
    advance("verify", checked, context, iteration=2, max_iterations=3)
    review = {
        "passed": True,
        "summary": "Movement verified",
        "findings": [],
        "follow_ups": ["Add a second garden in a later cycle"],
    }
    assert advance("review", review, context, iteration=2, max_iterations=3).next_step == "publish"
    assert "correction" not in context and context["analyse"] == scope
    assert context["review"]["follow_ups"] == review["follow_ups"]
    assert "deploy" not in context
    assert "follow_ups" in Review.model_json_schema()["required"]
    with pytest.raises(ValueError, match="unresolved"):
        Review.model_validate({**review, "findings": ["Movement still broken"]})
    blocked = {**review, "passed": False, "findings": ["Keyboard movement fails"]}
    decision = advance("review", blocked, context, iteration=3, max_iterations=3)
    assert decision.outcome == "attention" and decision.next_step is None
    assert context["correction"]["findings"] == blocked["findings"]


def test_model_context_keeps_correction_and_future_scope_separate():
    cycle = {
        "objective": "Game",
        "instruction": "",
        "template_id": "continuous_improvement",
        "stage": "develop",
        "iteration": 2,
        "config": {"max_iterations": 3},
        "context": {
            "correction": {"findings": ["Fix keyboard"]},
            "deferred_improvements": ["Future garden"],
        },
    }
    result = model_context(cycle)
    assert result["correction"] == cycle["context"]["correction"]
    assert result["deferred_improvements"] == ["Future garden"]
    assert result["cycle_budget"]["attempt"] == 2
    assert result["cycle_budget"]["max_attempts"] == 3


def test_feature_selection_replans_maintenance_before_creating_an_issue():
    proposed = {
        "needs_change": True,
        "title": "Tidy labels",
        "evidence": "Labels could be shorter",
        "objective_progress": "Less text",
        "acceptance_criteria": ["Short labels"],
        "delivery": {
            "kind": "maintenance",
            "user_capability": "Existing game",
            "discoverable_entry_point": "Same screen",
            "priority_evidence": "",
        },
    }
    context = {"feature_focus_version": 1}
    result = advance("analyse", proposed, context, iteration=1, max_iterations=None)
    assert result.next_step == "analyse" and "issue" not in context
    assert "complete feature" in context["selection_feedback"]["reason"]
    assert "analyse" not in context  # The rejected proposal is not an accepted scope.
    feature = {**proposed, "delivery": {**proposed["delivery"], "kind": "feature"}}
    assert (
        advance("analyse", feature, context, iteration=1, max_iterations=None).next_step == "issue"
    )
    assert "selection_feedback" not in context
    assert context["analyse"]["delivery"]["kind"] == "feature"
    # Old cycles and focused maintenance recipes keep their accepted contract.
    assert advance("analyse", proposed, {}, iteration=1, max_iterations=2).next_step == "issue"


@pytest.mark.parametrize("kind", ["operator_request", "critical_fix"])
def test_feature_priority_exception_requires_evidence(kind):
    proposal = {
        "needs_change": True,
        "title": "Repair control",
        "evidence": "Observed failure",
        "objective_progress": "Control works",
        "acceptance_criteria": ["Activate the control"],
        "delivery": {
            "kind": kind,
            "user_capability": "Use the control",
            "discoverable_entry_point": "Main screen",
            "priority_evidence": " ",
        },
    }
    context = {"feature_focus_version": 1}
    assert (
        advance("analyse", proposal, context, iteration=1, max_iterations=2).next_step == "analyse"
    )
    proposal["delivery"]["priority_evidence"] = "Latest operator decision requests this repair"
    assert advance("analyse", proposal, context, iteration=1, max_iterations=2).next_step == "issue"


def test_unlimited_corrections_keep_scope_and_release_gates():
    context = {"candidate_digest": "unchanged", "analyse": {"title": "A complete feature"}}
    failed = {
        "source_digest": "unchanged",
        "passed": False,
        "checks": [{"name": "Actual regression", "exit_code": 1, "output": "Fix control"}],
    }
    for attempt in (1, 100, 101, 1000):
        context["candidate_digest"] = failed["source_digest"] = str(attempt)
        result = advance("verify", failed, context, iteration=attempt, max_iterations=None)
        assert result.next_step == "develop" and result.outcome == "running"
        assert context["analyse"]["title"] == "A complete feature" and "publish" not in context
    stopped = advance(
        "verify", failed, context, iteration=1001, max_iterations=None, stop_on_failure=True
    )
    assert stopped.outcome == "attention"  # An explicit failure policy still applies.


def test_unlimited_model_context_never_exposes_obsolete_limits():
    cycle = {
        "objective": "App",
        "instruction": "",
        "template_id": "continuous_improvement",
        "stage": "analyse",
        "deadline": "expired",
        "iteration": 101,
        "tokens": 4000000,
        "model_calls": 100,
        "config": {"unlimited": True, "max_iterations": 2, "max_model_calls": 20},
        "context": {"selection_feedback": {"reason": "Choose a feature"}},
    }
    context = model_context(cycle)
    assert context["cycle_budget"] == {
        "tokens_used": 4000000,
        "model_calls_used": 100,
        "attempt": 101,
        "max_model_calls": None,
        "deadline": None,
        "max_attempts": None,
    }
    assert context["selection_feedback"] == cycle["context"]["selection_feedback"]


def test_whole_candidate_repairs_keep_all_failures_and_compact_history():
    context = {
        "parallel_developers": 3,
        "partition": {"interfaces": "Old constraints", "tasks": [{"paths": ["test.mjs"]}]},
        "candidate_digest": "one",
        "analyse": {"title": "Accepted feature"},
    }
    failures = ["not ok 41 - movement\n  error: stopped", "not ok 42 - keyboard\n  error: stuck"]
    result = {
        "source_digest": "one",
        "passed": False,
        "checks": [
            {
                "name": "Node",
                "exit_code": 1,
                "output": "ok - noise\n" * 400,
                "failures": failures,
                "failures_omitted": 2,
            }
        ],
    }
    transition = advance("verify", result, context, iteration=1, max_iterations=None)
    assert transition.next_step == "develop" and "partition" not in context
    assert all(
        any(failure in finding for finding in context["correction"]["findings"])
        for failure in failures
    )
    assert "2 additional failure blocks omitted" in context["correction"]["findings"][-1]
    for attempt in range(2, 7):
        context["candidate_digest"] = str(attempt)
        context["develop"] = {"summary": f"Repair {attempt}"}
        result["source_digest"] = str(attempt)
        advance("verify", result, context, iteration=attempt, max_iterations=None)
    assert len(context["correction_history"]) == 3
    assert context["correction_history"][-1]["candidate_digest"] == "5"
    assert context["correction_history"][-1]["repair_summary"] == "Repair 6"
    assert context["analyse"]["title"] == "Accepted feature"
    model = model_context(
        {
            "objective": "Game",
            "instruction": "",
            "template_id": "bug_repair",
            "stage": "develop",
            "context": context,
        }
    )
    assert model["developer_task"] is None and model["peer_tasks"] == []
    assert model["interfaces"] is None and model["repair_ownership"]
    assert model["correction_history"] == context["correction_history"]


def test_identical_failed_candidate_stops_after_two_ineffective_repairs():
    context = {"candidate_digest": "same", "parallel_developers": 3}
    result = {
        "source_digest": "same",
        "passed": False,
        "checks": [{"name": "Node", "exit_code": 1, "output": "broken"}],
    }
    for attempt in (1, 2):
        assert (
            advance("verify", result, context, iteration=attempt, max_iterations=None).next_step
            == "develop"
        )
    stopped = advance("verify", result, context, iteration=3, max_iterations=None)
    assert stopped.outcome == "attention" and stopped.next_step is None
    assert "same failing candidate" in stopped.reason
    assert "publish" not in context and context["verify"]["passed"] is False
    context["candidate_digest"] = result["source_digest"] = "fixed"
    assert (
        advance("verify", result, context, iteration=4, max_iterations=None).next_step == "develop"
    )
    assert context["correction"]["repeated_candidate_count"] == 0


def test_queued_legacy_correction_partition_drains_without_restricting_repair():
    context = {"parallel_developers": 3, "correction": {"findings": ["UI broken"]}}
    proposal = {
        "interfaces": "Old tests-only scope",
        "tasks": [
            {"title": "Tests", "instruction": "Only touch tests", "paths": ["game.test.mjs"]}
        ],
    }
    assert (
        advance("partition", proposal, context, iteration=7, max_iterations=None).next_step
        == "develop"
    )
    assert "partition" not in context


def test_legacy_partition_refreshes_missing_runner_failures_before_repair():
    context = {
        "parallel_developers": 3,
        "correction": {"stage": "verify"},
        "verify": {
            "checks": [
                {
                    "name": "Node behavioral tests",
                    "exit_code": 1,
                    "output": "Middle of output omitted",
                }
            ]
        },
    }
    proposal = {
        "interfaces": "Previous",
        "tasks": [{"title": "Repair", "instruction": "Repair", "paths": ["game.test.mjs"]}],
    }
    assert (
        advance("partition", proposal, context, iteration=7, max_iterations=None).next_step
        == "verify"
    )
    assert "partition" not in context
    context["verify"]["checks"][0]["failures"] = []
    assert (
        advance("partition", proposal, context, iteration=7, max_iterations=None).next_step
        == "develop"
    )
