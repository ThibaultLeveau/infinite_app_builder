from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from devloop.settings import Settings
from devloop.web.app import create_app
from devloop.workflow.development_contracts import DevelopmentConfig


def test_development_contracts_and_read_access_are_protected(tmp_path):
    app = create_app(
        Settings(
            _env_file=None,
            environment="test",
            docs_dir=tmp_path,
            operator_proxy_secret="synthetic-proxy-" + "x" * 32,
        )
    )
    identity = str(uuid4())
    with TestClient(app) as client:
        assert client.get(f"/api/v1/projects/{identity}/development").status_code == 401
        assert client.get(f"/projects/{identity}/development/progress").status_code == 401
        assert client.get(f"/api/v1/projects/{identity}/changelog").status_code == 401
        assert client.get(f"/projects/{identity}/changelog").status_code == 401
        schema = client.get("/api/openapi.json").json()
        assert "get" in schema["paths"]["/api/v1/projects/{project_id}/development"]
        history = schema["paths"]["/api/v1/projects/{project_id}/changelog"]["get"]
        assert history["responses"]["200"]["content"]["application/json"]["schema"][
            "$ref"
        ].endswith("/ProjectChangelog")
        assert (
            next(p for p in history["parameters"] if p["name"] == "limit")["schema"]["maximum"]
            == 50
        )
        assert "put" in schema["paths"]["/api/v1/projects/{project_id}/development"]
        assert "post" in schema["paths"]["/api/v1/projects/{project_id}/development/actions"]
        assert (
            "retry_candidate"
            in schema["components"]["schemas"]["DevelopmentAction"]["properties"]["action"]["enum"]
        )
        assert (
            "retry_candidate_available"
            in schema["components"]["schemas"]["DevelopmentSnapshot"]["properties"]
        )
        assert (
            "remove_limits"
            in schema["components"]["schemas"]["DevelopmentAction"]["properties"]["action"]["enum"]
        )
        assert (
            schema["components"]["schemas"]["DevelopmentConfig"]["properties"]["unlimited"][
                "default"
            ]
            is False
        )
        assert {"type": "null"} in schema["components"]["schemas"]["DevelopmentCycleView"][
            "properties"
        ]["deadline"]["anyOf"]
        assert {"latest_release", "reconcile_available", "recovery_reason"} <= set(
            schema["components"]["schemas"]["DevelopmentSnapshot"]["properties"]
        )
        assert {"attempt_limit", "token_limit", "model_call_limit"} <= set(
            schema["components"]["schemas"]["DevelopmentCycleView"]["properties"]
        )


@pytest.mark.parametrize(
    "value",
    [
        {"directory": "/home/deploy/projects/dev.thibault-leveau.com/target"},
        {"directory": "/home/deploy/.ssh"},
        {"directory": "/srv/target/../escape"},
        {"proxy_socket": "/srv/proxy/config.json"},
        {"max_tokens": -1},
        {"parallel_developers": 4},
        {"parallel_developers": 5},
        {"reasoning_effort": "ultra"},
        {"codex_timeout_minutes": 0},
        {"codex_timeout_minutes": -1},
        {"codex_timeout_minutes": 1441},
        {"codex_timeout_minutes": 1.5},
        {"public_url": "https://dev.thibault-leveau.com"},
        {"public_url": "https://user:password@example.invalid"},
    ],
)
def test_selected_recipe_rejects_reserved_targets_and_invalid_limits(value):
    with pytest.raises(ValidationError):
        DevelopmentConfig(**{"directory": "/srv/synthetic/game", "port": 18080, **value})


def test_decision_routes_and_exports_keep_operator_gate(tmp_path):
    app = create_app(
        Settings(
            _env_file=None,
            environment="test",
            docs_dir=tmp_path,
            operator_proxy_secret="synthetic-proxy-" + "x" * 32,
        )
    )
    with TestClient(app) as client:
        project = str(uuid4())
        for path in (
            f"/api/v1/projects/{project}/decisions",
            f"/api/v1/projects/{project}/decisions.md",
            f"/projects/{project}/decisions",
        ):
            assert client.get(path).status_code == 401
        schema = client.get("/api/openapi.json").json()
        assert {"get", "put"} <= schema["paths"]["/api/v1/projects/{project_id}/decisions"].keys()
        config = schema["components"]["schemas"]["DevelopmentConfig"]["properties"]
        assert config["parallel_developers"]["maximum"] == 3
        assert config["cycle_delay_seconds"]["minimum"] == 0
        assert config["max_tokens"]["deprecated"] is True
        assert {"type": "null"} in config["max_tokens"]["anyOf"]
        assert "max_tokens" not in schema["components"]["schemas"]["DevelopmentConfig"].get(
            "required", []
        )
        assert config["reasoning_effort"]["default"] == "xhigh"
        assert (
            "codex_timeout_minutes"
            not in schema["components"]["schemas"]["DevelopmentConfig"]["required"]
        )
        assert {"type": "null"} in config["codex_timeout_minutes"]["anyOf"]


def test_codex_timeout_defaults_to_disabled_and_accepts_explicit_duration():
    target = {"directory": "/srv/synthetic/game", "port": 18080}
    assert DevelopmentConfig(**target).codex_timeout_minutes is None
    assert DevelopmentConfig(**target, codex_timeout_minutes=None).codex_timeout_minutes is None
    assert DevelopmentConfig(**target, codex_timeout_minutes=45).codex_timeout_minutes == 45


@pytest.mark.parametrize("legacy", [None, 0, 1000, 10000001])
def test_legacy_token_setting_is_accepted_for_compatibility(legacy):
    DevelopmentConfig(directory="/srv/synthetic/game", port=18080, max_tokens=legacy)
