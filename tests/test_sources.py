import subprocess

import pytest
from github_fixture import SyntheticGitHub
from pydantic import ValidationError

from devloop.integrations.common import ConnectionFailure
from devloop.integrations.directories import listing_result, remote_listing
from devloop.integrations.github import GitHub
from devloop.integrations.secrets import PrivateStore
from devloop.workflow.sources import SourceInput


class Progress:
    attempted = False

    def check(self):
        pass

    def checkpoint_creation(self):
        assert not self.attempted
        self.attempted = True


@pytest.mark.parametrize("owner_type", ["User", "Organization"])
@pytest.mark.parametrize("visibility", ["private", "public"])
def test_creation_scope_identity_visibility_and_ambiguity(tmp_path, owner_type, visibility):
    api = SyntheticGitHub()
    api.app["owner"]["type"] = owner_type
    store = PrivateStore(tmp_path)
    store.save("github.json", api.app)
    adapter = GitHub(store, "https://example.invalid", api.request)
    job = {
        "action": "create_repository",
        "inputs": {"name": "new-project", "visibility": visibility, "account": "synthetic"},
    }
    progress = Progress()
    result = adapter.run(job, progress)
    assert progress.attempted
    assert result["details"]["repositories"][0]["private"] == (visibility == "private")
    assert result["details"]["repositories"][0]["name"] == "synthetic/new-project"
    with pytest.raises(ConnectionFailure, match="already exists"):
        adapter.run(job, Progress())
    api.fail_after = "create"
    job["inputs"]["name"] = "ambiguous"
    with pytest.raises(ConnectionFailure, match="may have completed"):
        adapter.run(job, Progress())
    assert "synthetic/ambiguous" in api.repositories
    api.installation["permissions"] = {"metadata": "read"}
    progress = Progress()
    with pytest.raises(ConnectionFailure, match="Repository creation"):
        adapter.run(job, progress)
    assert not progress.attempted


def test_directory_protocol_quotes_bounds_and_rejects_symlink_escape(tmp_path):
    root = tmp_path / "root with ' quote"
    root.mkdir()
    child = root / "literal $(touch unsafe)"
    child.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (root / "escape").symlink_to(outside, target_is_directory=True)
    config = {
        "host": "synthetic.invalid",
        "port": 22,
        "username": "test",
        "base_path": str(root),
        "host_fingerprint": "SHA256:" + "A" * 43,
    }

    def browse(path):
        result = subprocess.run(
            ["sh", "-c", remote_listing(config, str(path))], capture_output=True
        )
        return listing_result(config, result.returncode, result.stdout)

    result = browse(root)["details"]
    assert result["selectable"] == [str(root), str(child)]
    assert not result["parent"]
    assert browse(child)["details"]["parent"] == str(root)
    alias = tmp_path / "workspace-link"
    alias.symlink_to(root, target_is_directory=True)
    config["base_path"] = str(alias)
    assert browse(alias)["details"]["root"] == str(root)
    assert browse(child)["details"]["parent"] == str(root)
    with pytest.raises(ConnectionFailure, match="inside"):
        browse(root / "escape")
    assert not (root / "unsafe").exists()
    for i in range(205):
        (root / f"folder-{i}").mkdir()
    assert browse(root)["details"]["truncated"]


@pytest.mark.parametrize(
    "data",
    [
        {"action": "directories", "path": "/srv/../etc"},
        {"action": "directories", "name": "bad"},
        {"action": "repositories", "visibility": "public"},
        {"action": "create_repository", "name": "../escape"},
        {"action": "create_repository", "name": "x.git"},
    ],
)
def test_source_requests_reject_cross_action_or_unsafe_inputs(data):
    with pytest.raises(ValidationError):
        SourceInput(**data)
