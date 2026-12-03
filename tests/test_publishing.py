from copy import deepcopy
from uuid import uuid4

import pytest
from github_fixture import BASE, COMMIT, SyntheticGitHub
from pydantic import ValidationError

from devloop.integrations.common import Cancelled, ConnectionFailure
from devloop.integrations.publishing import GitHubPublishing
from devloop.integrations.secrets import PrivateStore
from devloop.workflow.publishing_contracts import FileChange, PublicationInput


class Progress:
    def __init__(self, value):
        self.value = value
        self.cancel = False

    def check(self):
        if self.cancel:
            raise Cancelled()

    def save(self, value):
        self.check()
        self.value["checkpoint"] = deepcopy(value)


def publication(kind="pull_request"):
    return {
        "id": str(uuid4()),
        "created_at": "2026-01-01T10:00:00+00:00",
        "kind": kind,
        "repository": "synthetic/target",
        "repository_id": 321,
        "installation_id": 789,
        "title": "Synthetic change",
        "body": "Reviewed body",
        "files": [{"path": "docs/example.md", "content": "  exact whitespace\n"}],
        "checkpoint": {"base_sha": BASE, "base_branch": "main"},
    }


@pytest.mark.parametrize("failure", ["/git/trees", "/git/commits", "/git/refs", "/pulls"])
def test_pr_recovery_never_duplicates_branch_or_pull_request(tmp_path, failure):
    api = SyntheticGitHub()
    store = PrivateStore(tmp_path)
    store.save("github.json", api.app)
    adapter = GitHubPublishing(store, api.request)
    value = publication()
    progress = Progress(value)
    api.fail_after = failure
    with pytest.raises(ConnectionFailure):
        adapter.run(value, progress)
    result = adapter.run(value, progress)
    assert (
        result["commit"] == COMMIT and result["url"] == "https://github.com/synthetic/target/pull/1"
    )
    assert len(api.pulls) == 1
    assert len([p for p, b in api.calls if p.endswith("/git/refs") and b]) == 1
    trees = [b for p, b in api.calls if p.endswith("/git/trees") and b]
    assert all(t["tree"][0]["content"] == "  exact whitespace\n" for t in trees)
    assert all("/merges" not in p and not p.endswith("/git/refs/heads/main") for p, _ in api.calls)
    assert "token" not in str(result) and "PRIVATE KEY" not in str(value["checkpoint"])


def test_ambiguous_issue_is_read_back_without_reposting(tmp_path):
    api, value = SyntheticGitHub(), publication("issue")
    store = PrivateStore(tmp_path)
    store.save("github.json", api.app)
    adapter, progress = GitHubPublishing(store, api.request), Progress(value)
    api.fail_after = "/issues"
    with pytest.raises(ConnectionFailure):
        adapter.run(value, progress)
    api.hide_objects = True
    with pytest.raises(ConnectionFailure, match="not send it twice"):
        adapter.run(value, progress)
    api.hide_objects = False
    assert adapter.run(value, progress)["url"].endswith("/issues/1")
    assert len(api.issues) == 1


def test_changed_target_base_and_cancel_are_fenced_before_writes(tmp_path):
    api, value = SyntheticGitHub(), publication()
    store = PrivateStore(tmp_path)
    store.save("github.json", api.app)
    adapter, progress = GitHubPublishing(store, api.request), Progress(value)
    api.repo["id"] = 999
    with pytest.raises(ConnectionFailure, match="identity"):
        adapter.run(value, progress)
    api.repo["id"] = 321
    api.base = "f" * 40
    with pytest.raises(ConnectionFailure, match="base branch changed"):
        adapter.run(value, progress)
    progress.cancel = True
    with pytest.raises(Cancelled):
        adapter.run(value, progress)
    assert not any(b for p, b in api.calls if p.startswith("/repos/"))


@pytest.mark.parametrize(
    "path",
    [
        "/etc/passwd",
        "../x",
        "a/../x",
        ".git/config",
        "a/.GIT/config",
        ".github/workflows/test.yml",
        "a\\b",
        "x\ny",
        "a//b",
        "a/",
    ],
)
def test_publication_path_boundaries(path):
    with pytest.raises(ValidationError):
        FileChange(path=path, content="text")


def test_publication_preserves_contents_and_rejects_platform_or_ambiguous_files():
    text = "\n  indented\n\n"
    assert FileChange(path="example.txt", content=text).content == text
    data = {
        "kind": "pull_request",
        "repository": "synthetic/target",
        "connection_version": 3,
        "title": "A change",
        "files": [{"path": "a", "content": text}],
    }
    assert PublicationInput(**data).files[0].content == text
    for changes in (
        {"repository": "ThibaultLeveau/infinite_app_builder"},
        {"kind": "issue"},
        {"files": []},
        {"files": [{"path": "a", "content": ""}, {"path": "a/b", "content": ""}]},
    ):
        with pytest.raises(ValidationError):
            PublicationInput(**{**data, **changes})


def test_regular_file_modes_preserved_and_symlink_paths_rejected(tmp_path):
    api, value = SyntheticGitHub(), publication()
    store = PrivateStore(tmp_path)
    store.save("github.json", api.app)
    adapter = GitHubPublishing(store, api.request)
    api.tree_entries = [{"path": "docs", "type": "blob", "mode": "120000"}]
    with pytest.raises(ConnectionFailure, match="symlink"):
        adapter.run(value, Progress(value))
    assert not any(b for p, b in api.calls if p.startswith("/repos/"))
    api.tree_entries = [
        {"path": "docs", "type": "tree", "mode": "040000"},
        {"path": "docs/example.md", "type": "blob", "mode": "100755"},
    ]
    adapter.run(value, Progress(value))
    tree = next(b for p, b in api.calls if p.endswith("/git/trees"))
    assert tree["tree"][0]["mode"] == "100755"
