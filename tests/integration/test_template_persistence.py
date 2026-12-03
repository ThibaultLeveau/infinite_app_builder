import os
import re
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from source_fixture import seed
from sqlalchemy import func, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from devloop.settings import Settings
from devloop.storage.runs_models import Run
from devloop.web.app import create_app
from devloop.workflow.contracts import LoopInput

pytestmark = pytest.mark.integration
TOKEN = "synthetic-template-test-" + "x" * 32


def test_template_selection_retry_conflict_restart_and_no_execution(tmp_path):
    url = os.environ.get("DEVLOOP_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Run make integration with disposable PostgreSQL")
    assert make_url(url).database == "devloop_test"
    settings = Settings(
        _env_file=None,
        environment="test",
        database_url=url,
        docs_dir=tmp_path,
        public_base_url="http://testserver",
        operator_api_token=TOKEN,
    )
    app = create_app(settings)
    sources = seed(app.state.engine)
    headers = {"X-DevLoop-Api-Key": TOKEN, "Idempotency-Key": str(uuid4())}
    with TestClient(app) as client:
        project = client.post(
            "/api/v1/projects",
            headers=headers,
            json={"name": "Template test " + str(uuid4()), **sources},
        ).json()
        path = f"/api/v1/projects/{project['id']}/loop"
        form_path = f"/projects/{project['id']}/loop"
        payload = {
            "template_id": "continuous_improvement",
            "template_version": 1,
            "objective": "Help synthetic users finish their daily tasks",
            "instruction": "Keep keyboard access",
            "max_concurrency": 3,
        }
        headers["Idempotency-Key"] = str(uuid4())
        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(
                pool.map(lambda _: client.put(path, headers=headers, json=payload), range(3))
            )
        assert all(r.status_code == 200 for r in results), [r.text for r in results]
        assert all(r.json() == results[0].json() for r in results)
        saved = results[0].json()
        assert saved["execution_enabled"] is False
        assert saved["version"] == 1
        headers["Idempotency-Key"] = str(uuid4())
        assert client.put(path, headers=headers, json=payload).status_code == 409
        # A preview must not persist a selection or overwrite existing operator input.
        preview = client.get(form_path + "?template=bug_repair")
        assert preview.status_code == 200
        assert "Template selected for preview" in preview.text
        assert payload["objective"] in preview.text
        assert client.get(path).json() == saved
        assert client.get(form_path + "?template=unknown").status_code == 404
        fields = {
            name: re.search(rf'name="{name}" value="([^"]+)"', preview.text)[1]
            for name in ("_csrf", "_key")
        }
        form = {
            **fields,
            "version": 1,
            "template_id": "bug_repair",
            "template_version": "1",
            "objective": "",
        }
        assert client.post(form_path, data=form).status_code == 403
        invalid = client.post(form_path, data=form, headers={"Origin": "http://testserver"})
        assert invalid.status_code == 422
        assert 'value="bug_repair" selected' in invalid.text
        assert "application objective is required" in invalid.text
        assert client.get(path).json() == saved
        form["objective"] = "Fix <script>synthetic</script> task sorting"
        valid = client.post(form_path, data=form, headers={"Origin": "http://testserver"})
        assert valid.status_code == 200, valid.text
        assert "&lt;script&gt;" in valid.text
        assert "<script>synthetic</script>" not in valid.text
        saved = client.get(path).json()
        assert saved["template_id"] == "bug_repair"
        assert saved["version"] == 2
        # Simulate the receipt shape written by the previous release. A retry must
        # return that historical response without replacing the newly selected recipe.
        legacy = LoopInput().model_dump(exclude={"template_id", "template_version", "objective"})
        legacy_key = str(uuid4())
        app.state.workspace.repository.mutate(
            legacy_key,
            f"loop:{project['id']}",
            legacy,
            lambda _: {**legacy, "version": 1, "project_id": project["id"]},
        )
        headers["Idempotency-Key"] = legacy_key
        replay = client.put(path, headers=headers, json=legacy)
        assert replay.status_code == 200, replay.text
        assert replay.json()["template_id"] == "custom"
        assert replay.json()["version"] == 1
        assert client.get(path).json() == saved
        assert (
            client.put(path, headers=headers, json={**legacy, "objective": "Changed"}).status_code
            == 409
        )
        with Session(app.state.engine) as session:
            assert (
                session.scalar(
                    select(func.count()).select_from(Run).where(Run.project_id == project["id"])
                )
                == 0
            )
    with TestClient(create_app(settings)) as restarted:
        assert restarted.get(path).json() == saved
