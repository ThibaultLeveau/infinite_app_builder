import json

import pytest

from devloop.workflow.runs import job_input, validated_result


@pytest.mark.parametrize(
    "changes",
    [
        {"checks": []},
        {"checks": [{"name": "fixture", "exit_code": 1, "output": "failed"}]},
        {"files": {"../../host": "unsafe"}},
        {"files": {"store.py": "x" * 16001}},
        {"command": "unapproved command"},
        {"commit_sha": "not-a-commit"},
    ],
)
def test_invalid_runner_evidence_is_rejected(changes):
    result = {
        "ok": True,
        "summary": "Completed verification",
        "checks": [{"name": "fixture", "exit_code": 0, "output": "OK"}],
    }
    with pytest.raises(ValueError):
        validated_result("verify", json.dumps({**result, **changes}))


def test_conflicting_branch_artifacts_are_not_silently_overwritten():
    with pytest.raises(ValueError, match="Conflicting predecessor"):
        job_input(
            {
                "parents": [
                    {"output": {"files": {"store.py": "first change"}}},
                    {"output": {"files": {"store.py": "conflicting change"}}},
                ]
            }
        )


def test_review_approval_cannot_override_failed_subprocess_evidence():
    with pytest.raises(ValueError, match="Check evidence"):
        validated_result(
            "reviewer",
            json.dumps(
                {
                    "ok": True,
                    "summary": "Reported approval",
                    "agent": {"summary": "Approved", "outcome": "approved", "findings": []},
                    "checks": [{"name": "regression", "exit_code": 1, "output": "FAILED"}],
                }
            ),
        )
