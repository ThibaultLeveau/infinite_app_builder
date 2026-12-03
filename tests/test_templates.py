from fastapi.testclient import TestClient
from test_security import API, hosted_app


def test_template_catalog_is_protected_and_describes_explicit_execution(tmp_path):
    with TestClient(hosted_app(tmp_path), base_url="https://testserver") as client:
        for path in ("/workflow-templates", "/api/v1/workflow-templates"):
            assert client.get(path).status_code == 401
        client.headers["X-DevLoop-Api-Key"] = API
        catalog = client.get("/api/v1/workflow-templates").json()
        assert len(catalog) == 5
        assert len({item["id"] for item in catalog}) == 5
        for item in catalog:
            assert item["execution_available"] is True
            assert client.get(f"/api/v1/workflow-templates/{item['id']}").json() == item
        continuous = catalog[0]
        assert continuous["repeat_policy"] == "until_paused"
        assert [stage["key"] for stage in continuous["stages"]] == [
            "objective",
            "orchestrate",
            "analyse",
            "issue",
            "branch",
            "develop",
            "verify",
            "review",
            "pull_request",
            "merge",
            "deploy",
            "repeat",
        ]
        assert client.get("/api/v1/workflow-templates/unknown").status_code == 404
        html = client.get("/workflow-templates")
        assert html.status_code == 200
        assert "Saving a template does not start execution" in html.text
        assert "Create a project" in html.text
        schema = client.get("/api/openapi.json").json()
        assert "/api/v1/workflow-templates/{template_id}" in schema["paths"]
