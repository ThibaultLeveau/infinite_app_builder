import base64
import copy
import hashlib
from urllib.parse import unquote, urlsplit
from uuid import uuid4

import pytest

from devloop.integrations import development_github as module
from devloop.integrations.common import ConnectionFailure
from devloop.workflow.loop import digest


class Progress:
    def __init__(self):
        self.saved = {}

    def check(self):
        pass

    def save(self, value):
        self.saved = copy.deepcopy(value)


class GitHub:
    def __init__(self):
        self.files, self.commits, self.trees, self.blobs = {}, {}, {}, {}
        self.refs, self.issues, self.pulls, self.writes = {}, [], [], []
        self.checks, self.statuses, self.reviews = [], [], []
        self.permissions = dict(module.LIVE_PERMISSIONS)
        self.fail_issue_response = False
        self.fail_merge_response = False
        self.external_head = False

    def tree(self, files):
        value = hashlib.sha1(str(sorted(files.items())).encode()).hexdigest()
        entries = []
        for path, content in files.items():
            blob = hashlib.sha1(content.encode()).hexdigest()
            self.blobs[blob] = content
            entries.append(
                {
                    "path": path,
                    "type": "blob",
                    "mode": "100644",
                    "sha": blob,
                    "size": len(content.encode()),
                }
            )
        self.trees[value] = {"sha": value, "tree": entries, "truncated": False}
        return value

    def commit(self, tree, number):
        identity = hashlib.sha1((tree + str(number)).encode()).hexdigest()
        self.commits[identity] = {"sha": identity, "tree": {"sha": tree}}
        return identity

    def request(self, path, token=None, body=None, *, missing_ok=False, method=None):
        if body is not None:
            self.writes.append((path, copy.deepcopy(body), method))
        if path.endswith("/installation"):
            return {"id": 789, "account": {"id": 42}, "permissions": self.permissions}
        if path == "/app/installations/789/access_tokens":
            assert body["repository_ids"] == [321]
            assert body["permissions"] == module.LIVE_PERMISSIONS
            return {"token": "synthetic-token"}
        assert token == "synthetic-token"
        p = unquote(urlsplit(path).path.removeprefix("/repos/synthetic/target"))
        if p == "":
            return {"id": 321, "full_name": "synthetic/target", "default_branch": "main"}
        if p == "/contents/README.md":
            assert method == "PUT" and not self.refs
            self.files = {"README.md": base64.b64decode(body["content"]).decode()}
            self.refs["main"] = self.commit(self.tree(self.files), 0)
            return {}
        if p.startswith("/git/ref/heads/"):
            ref = p.removeprefix("/git/ref/heads/")
            if ref not in self.refs and missing_ok:
                return None
            return {"object": {"sha": self.refs[ref]}}
        if p == "/git/refs":
            ref = body["ref"].removeprefix("refs/heads/")
            assert ref not in self.refs
            self.refs[ref] = body["sha"]
            return {}
        if p.startswith("/git/refs/heads/"):
            assert method == "PATCH" and body["force"] is False
            self.refs[p.removeprefix("/git/refs/heads/")] = body["sha"]
            return {}
        if p.startswith("/git/commits/"):
            return copy.deepcopy(self.commits[p.split("/")[-1]])
        if p == "/git/commits":
            return {"sha": self.commit(body["tree"], body["message"])}
        if p.startswith("/git/trees/"):
            return copy.deepcopy(self.trees[p.split("/")[-1]])
        if p == "/git/trees":
            return {"sha": self.tree({v["path"]: v["content"] for v in body["tree"]})}
        if p.startswith("/git/blobs/"):
            return {
                "encoding": "base64",
                "content": base64.b64encode(self.blobs[p.split("/")[-1]].encode()).decode(),
            }
        if p == "/issues":
            if body is not None:
                self.issues.append(
                    {**body, "number": len(self.issues) + 1, "user": {"login": "synthetic[bot]"}}
                )
                if self.fail_issue_response:
                    raise ConnectionFailure("Synthetic response lost")
                return copy.deepcopy(self.issues[-1])
            return copy.deepcopy(self.issues)
        if p == "/pulls":
            if body is not None:
                self.pulls.append(
                    {
                        **body,
                        "number": len(self.pulls) + 10,
                        "user": {"login": "synthetic[bot]"},
                        "state": "open",
                        "merged": False,
                        "mergeable": True,
                        "mergeable_state": "clean",
                        "head": {"sha": self.refs[body["head"]], "repo": {"id": 321}},
                        "base": {"ref": body["base"]},
                    }
                )
                return copy.deepcopy(self.pulls[-1])
            return copy.deepcopy(self.pulls)
        if p.endswith("/check-runs"):
            return {"check_runs": self.checks}
        if p.endswith("/status"):
            return {"statuses": self.statuses, "total_count": len(self.statuses)}
        if p.endswith("/reviews"):
            return copy.deepcopy(self.reviews)
        if p == "/pulls/10":
            return copy.deepcopy(self.pulls[0])
        if p == "/pulls/10/merge":
            assert method == "PUT" and body["sha"] == self.pulls[0]["head"]["sha"]
            assert body["merge_method"] == "squash"
            head = body["sha"]
            merged = self.commit(self.commits[head]["tree"]["sha"], "merge")
            self.refs["main"] = merged
            self.pulls[0].update(merged=True, merge_commit_sha=merged)
            if self.fail_merge_response:
                raise ConnectionFailure("Synthetic merge response lost")
            return {"merged": True}
        raise AssertionError((p, body, method))


@pytest.fixture
def context(monkeypatch):
    monkeypatch.setattr(module, "app_token", lambda _: "synthetic-jwt")

    class Store:
        def load(self, _):
            return {"id": 7, "slug": "synthetic", "owner": {"id": 42}}

    github = GitHub()
    adapter = module.GitHubDevelopment(Store(), github.request)
    claim = {
        "job": {"stage": "snapshot", "checkpoint": {}},
        "cycle": {
            "id": str(uuid4()),
            "created_at": "2026-12-03T00:00:00Z",
            "context": {},
            "config": {"repository": "synthetic/target", "repository_id": 321},
        },
    }
    return github, adapter, claim


def stage(adapter, claim, name, progress=None):
    claim["job"].update(stage=name, checkpoint={})
    return adapter.run(claim, progress or Progress())


def candidate(adapter, claim):
    ctx = claim["cycle"]["context"]
    ctx.update(stage(adapter, claim, "snapshot"))
    ctx["analyse"] = {
        "title": "Mow synthetic grass",
        "evidence": "No playable screen",
        "objective_progress": "Add first action",
        "acceptance_criteria": ["Mow"],
    }
    ctx["issue"] = stage(adapter, claim, "issue")
    ctx["branch"] = stage(adapter, claim, "branch")
    ctx["candidate"] = {
        **ctx["source"],
        "index.html": "<main>Test</main>",
        "game.test.mjs": "// synthetic test fixture",
    }
    ctx["candidate_digest"] = digest(ctx["candidate"])
    ctx["develop"] = {"summary": "Add synthetic game"}
    ctx["verify"] = {"passed": True, "source_digest": ctx["candidate_digest"], "test_files": 1}
    ctx["review"] = {"passed": True}
    ctx["publish"] = stage(adapter, claim, "publish")
    return ctx


def test_empty_repository_to_checked_merge_and_lost_merge_response(context):
    github, adapter, claim = context
    ctx = candidate(adapter, claim)
    assert len(github.issues) == len(github.pulls) == 1
    assert github.pulls[0]["draft"] is False
    progress = Progress()
    github.fail_merge_response = True
    with pytest.raises(ConnectionFailure):
        stage(adapter, claim, "merge", progress)
    claim["job"]["checkpoint"] = progress.saved
    result = adapter.run(claim, Progress())
    assert result["merged"] and result["checks_passed"]
    assert result["head_sha"] == ctx["publish"]["head_sha"]
    assert sum(p.endswith("/merge") for p, _, _ in github.writes) == 1


def test_reset_repository_with_an_empty_tree_can_start_without_bootstrap(context):
    github, adapter, claim = context
    github.refs["main"] = github.commit("4b825dc642cb6eb9a060e54bf8d69288fbee4904", 1)
    # No tree object is served, matching GitHub's 404 for the reset empty tree.
    result = stage(adapter, claim, "snapshot")
    assert result["source"] == {}
    assert result["base_sha"] == github.refs["main"]
    assert not any(path.endswith("/contents/README.md") for path, _, _ in github.writes)


def test_changed_installation_is_rejected_before_publication_token(context):
    github, adapter, claim = context
    claim["cycle"]["config"]["installation_id"] = 999
    with pytest.raises(ConnectionFailure, match="installation changed"):
        stage(adapter, claim, "snapshot")
    assert github.writes == []


def test_lost_issue_response_reconciles_without_duplicate_and_missing_object_is_not_replayed(
    context,
):
    github, adapter, claim = context
    ctx = claim["cycle"]["context"]
    ctx.update(stage(adapter, claim, "snapshot"))
    ctx["analyse"] = {
        "title": "Synthetic",
        "evidence": "Absent",
        "objective_progress": "Play",
        "acceptance_criteria": ["Play"],
    }
    progress = Progress()
    github.fail_issue_response = True
    with pytest.raises(ConnectionFailure):
        stage(adapter, claim, "issue", progress)
    claim["job"]["checkpoint"] = progress.saved
    assert adapter.run(claim, Progress())["number"] == 1
    github.issues.clear()
    with pytest.raises(ConnectionFailure, match="not be sent twice"):
        adapter.run(claim, Progress())
    assert sum(p.endswith("/issues") for p, _, _ in github.writes) == 1


@pytest.mark.parametrize("gate", ["failure", "pending", "review", "protection", "head", "base"])
def test_release_gates_prevent_merge_for_unverified_revision(context, gate):
    github, adapter, claim = context
    candidate(adapter, claim)
    if gate in ("failure", "pending"):
        github.checks = [
            {
                "status": "completed" if gate == "failure" else "in_progress",
                "conclusion": "failure" if gate == "failure" else None,
            }
        ]
    elif gate == "review":
        github.reviews = [{"state": "CHANGES_REQUESTED", "user": {"id": 100}}]
    elif gate == "protection":
        github.pulls[0]["mergeable_state"] = "blocked"
    elif gate == "head":
        github.pulls[0]["head"]["sha"] = "e" * 40
    else:
        github.refs["main"] = "f" * 40
    if gate in ("failure", "head", "base"):
        with pytest.raises(ConnectionFailure):
            stage(adapter, claim, "merge")
    else:
        assert stage(adapter, claim, "merge")["pending"]
    assert not any(p.endswith("/merge") for p, _, _ in github.writes)


@pytest.mark.parametrize("checks", ["read", "write"])
@pytest.mark.parametrize("statuses", ["read", "write"])
def test_read_or_write_grants_allow_merge_with_read_only_check_tokens(context, checks, statuses):
    github, adapter, claim = context
    github.permissions.update(checks=checks, statuses=statuses)
    candidate(adapter, claim)
    assert stage(adapter, claim, "merge")["merged"]
    tokens = [body for path, body, _ in github.writes if path.endswith("/access_tokens")]
    assert tokens
    for token in tokens:
        assert token["repository_ids"] == [321]
        assert token["permissions"]["checks"] == token["permissions"]["statuses"] == "read"


@pytest.mark.parametrize(
    ("permission", "grant"),
    [
        ("checks", None),
        ("statuses", None),
        ("checks", "none"),
        ("statuses", "none"),
        ("checks", "admin"),
        ("metadata", None),
        ("contents", "read"),
        ("issues", "read"),
        ("pull_requests", "read"),
    ],
)
def test_missing_or_insufficient_permissions_reject_before_token_creation(
    context, permission, grant
):
    github, adapter, claim = context
    if grant is None:
        github.permissions.pop(permission)
    else:
        github.permissions[permission] = grant
    with pytest.raises(ConnectionFailure, match="Checks"):
        stage(adapter, claim, "snapshot")
    assert github.writes == []


def test_changed_verification_prevents_external_writes(context):
    github, adapter, claim = context
    ctx = candidate(adapter, claim)
    ctx["candidate"]["index.html"] += "Changed after checks"
    count = len(github.writes)
    with pytest.raises(ConnectionFailure, match="verification"):
        stage(adapter, claim, "publish")
    # Only a fresh scoped token was requested; no repository write was sent.
    assert all("/access_tokens" in p for p, _, _ in github.writes[count:])
