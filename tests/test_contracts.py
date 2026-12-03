import pytest
from pydantic import TypeAdapter, ValidationError

from devloop.workflow.contracts import ChatInput, IntegrationInput, LoopInput, ProjectInput


@pytest.mark.parametrize("value", ["", "   ", "x" * 101, "bad\0name"])
def test_project_names_are_validated(value):
    with pytest.raises(ValidationError):
        ProjectInput(name=value)


def test_platform_cannot_be_a_target():
    with pytest.raises(ValidationError, match="platform"):
        ProjectInput(name="Test", repository="THIBAULTLEVEAU/infinite_app_builder")


@pytest.mark.parametrize(
    "payload",
    [
        {"max_iterations": 101},
        {"max_runtime_minutes": 0},
        {"interval_minutes": 4},
        {"cadence": "cron"},
        {"execution_enabled": True},
        {"template_id": "invented"},
        {"template_id": "continuous_improvement", "objective": "  "},
        {"template_id": "bug_repair", "objective": "x", "template_version": 2},
        {"objective": "x" * 4001},
    ],
)
def test_loop_limits_and_unavailable_execution(payload):
    with pytest.raises(ValidationError):
        LoopInput(**payload)


@pytest.mark.parametrize(
    "payload",
    [
        {"kind": "slack", "config": {}},
        {"kind": "github", "config": {"credential_ref": "secret-token-value"}},
        {"kind": "github", "config": {"token": "must-not-store"}},
        {"kind": "ssh", "config": {"host": "host; touch /tmp/unwanted"}},
        {"kind": "ssh", "config": {"base_path": "/srv/../home"}},
        {"kind": "ssh", "config": {"base_path": "~/work"}},
        {"kind": "ssh", "config": {"host_fingerprint": "unknown"}},
        {"kind": "ssh", "config": {"port": 0}},
    ],
)
def test_profiles_reject_unsupported_or_unsafe_inputs(payload):
    with pytest.raises(ValidationError):
        TypeAdapter(IntegrationInput).validate_python(payload)


def test_saved_chat_requires_a_real_nonempty_message():
    with pytest.raises(ValidationError):
        ChatInput(message=" \n ")
