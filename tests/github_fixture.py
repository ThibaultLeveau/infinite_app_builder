"""Synthetic GitHub protocol server state; test-only, never shipped with the app."""

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from devloop.integrations.common import ConnectionFailure
from devloop.integrations.github import CREATION_PERMISSION, PERMISSIONS

BASE = "a" * 40
COMMIT = "b" * 40


class SyntheticGitHub:
    def __init__(self):
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.app = {
            "id": 123,
            "slug": "synthetic-devloop",
            "owner": {"id": 456, "login": "synthetic"},
            "permissions": {**PERMISSIONS, **CREATION_PERMISSION},
            "public": False,
            "pem": key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            ).decode(),
        }
        self.repo = {
            "id": 321,
            "full_name": "synthetic/target",
            "default_branch": "main",
            "private": True,
            "size": 1,
        }
        self.repositories = {self.repo["full_name"]: self.repo}
        self.installation = {
            "id": 789,
            "account": self.app["owner"],
            "permissions": {**PERMISSIONS, **CREATION_PERMISSION},
        }
        self.calls, self.issues, self.pulls = [], [], []
        self.branch = None
        self.fail_after = None
        self.hide_objects = False
        self.base = BASE
        self.tree_entries = []

    def request(self, path, token=None, body=None, *, missing_ok=False):
        self.calls.append((path, body))
        if path.startswith("/app-manifests/") or path == "/app":
            return self.app
        if path.startswith("/app/installations?"):
            return [self.installation]
        if path == "/app/installations/789":
            return self.installation
        if path == "/app/installations/789/access_tokens":
            if body["permissions"].get("contents") == "read":
                assert body == {"permissions": {"contents": "read", "metadata": "read"}}
            elif body["permissions"] == {**CREATION_PERMISSION, "metadata": "read"}:
                assert "repository_ids" not in body
            elif body["permissions"] == {"metadata": "read"}:
                assert len(body["repository_ids"]) == 1
            else:
                assert body["repository_ids"] == [321]
                assert body["permissions"] in (
                    {"issues": "write", "metadata": "read"},
                    {"contents": "write", "pull_requests": "write", "metadata": "read"},
                )
            return {"token": "synthetic-token"}
        if path.startswith("/installation/repositories?"):
            return {"repositories": list(self.repositories.values())}
        if path in ("/user/repos", "/orgs/synthetic/repos"):
            result = {
                "id": 322 + len(self.repositories),
                "full_name": "synthetic/" + body["name"],
                "private": body["private"],
                "owner": self.app["owner"],
                "default_branch": None,
            }
            self.repositories[result["full_name"]] = result
            if self.fail_after == "create":
                raise ConnectionFailure("Synthetic response lost")
            return result
        if path.startswith("/repos/") and path.count("/") == 3:
            result = self.repositories.get(path.removeprefix("/repos/"))
            if result is None:
                assert missing_ok
            return result
        assert path.startswith("/repos/synthetic/target")
        suffix = path.removeprefix("/repos/synthetic/target")
        if not suffix:
            return self.repo
        if suffix == "/git/ref/heads/main":
            return {"object": {"sha": self.base}}
        if suffix == "/git/commits/" + BASE:
            return {"tree": {"sha": "c" * 40}}
        if suffix == "/git/trees/" + "c" * 40 + "?recursive=1":
            return {"tree": self.tree_entries, "truncated": False}
        if suffix == "/git/trees":
            assert body["base_tree"] == "c" * 40
            result = {"sha": "d" * 40}
        elif suffix == "/git/commits":
            assert body["parents"] == [BASE]
            result = {"sha": COMMIT}
        elif suffix.startswith("/git/ref/heads/devloop%2F"):
            assert missing_ok
            return {"object": {"sha": self.branch}} if self.branch else None
        elif suffix == "/git/refs":
            assert body["ref"].startswith("refs/heads/devloop/") and self.branch is None
            self.branch = body["sha"]
            result = {"object": {"sha": self.branch}}
        elif suffix.startswith("/issues?"):
            return [] if self.hide_objects else self.issues
        elif suffix.startswith("/pulls?"):
            return [] if self.hide_objects else self.pulls
        elif suffix in ("/issues", "/pulls"):
            result = {"number": 1, **body, "user": {"login": "synthetic-devloop[bot]"}}
            if suffix == "/pulls":
                assert body["draft"] is True and body["base"] == "main"
                assert self.branch == COMMIT
                result.update(head={"sha": COMMIT}, base={"ref": "main"})
                self.pulls.append(result)
            else:
                self.issues.append(result)
        else:
            raise AssertionError("Unexpected synthetic GitHub endpoint: " + suffix)
        if self.fail_after == suffix:
            self.fail_after = None
            raise ConnectionFailure("Synthetic response lost after GitHub accepted the write.")
        return result
