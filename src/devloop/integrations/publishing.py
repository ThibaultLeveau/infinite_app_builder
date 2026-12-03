"""Bounded GitHub writes and reconciliation, called only by the trusted publisher."""

import re
from urllib.parse import quote, urlencode

from devloop.integrations.common import ConnectionFailure, github_request
from devloop.integrations.github import app_token


class GitHubPublishing:
    def __init__(self, store, request=github_request):
        self.store, self.request = store, request

    def run(self, publication, progress):
        p = publication
        cp = dict(p["checkpoint"])
        app = self.store.load("github.json")
        if not app:
            raise ConnectionFailure("Connect GitHub again before publishing.")
        repository = p["repository"]
        if (
            not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository)
            or repository.casefold() == "thibaultleveau/infinite_app_builder"
        ):
            raise ConnectionFailure("Select a separate target repository.")
        root = f"/repos/{repository}"
        jwt = app_token(app)
        progress.check()
        installation = self.request(f"/app/installations/{p['installation_id']}", jwt)
        if installation["account"]["id"] != app["owner"]["id"] or installation.get("suspended_at"):
            raise ConnectionFailure("GitHub installation access changed. Reconnect and verify it.")
        permissions = {
            "metadata": "read",
            **(
                {"issues": "write"}
                if p["kind"] == "issue"
                else {"contents": "write", "pull_requests": "write"}
            ),
        }
        progress.check()
        token = self.request(
            f"/app/installations/{p['installation_id']}/access_tokens",
            jwt,
            body={"repository_ids": [p["repository_id"]], "permissions": permissions},
        )["token"]

        def request(path, body=None, **options):
            progress.check()
            return self.request(root + path, token, body=body, **options)

        def save(**values):
            cp.update(values)
            progress.save(cp.copy())

        repo = request("")
        if (
            repo["id"] != p["repository_id"]
            or repo["full_name"].casefold() != repository.casefold()
            or repo.get("archived")
            or repo.get("disabled")
        ):
            raise ConnectionFailure(
                "Repository identity or write availability changed. Verify it again."
            )
        marker = f"<!-- devloop-publication:{p['id']} -->"
        body = p["body"] + "\n\n" + marker
        bot = app["slug"] + "[bot]"

        def find_existing(kind, branch=None):
            for page in range(1, 11):
                query = {"state": "all", "per_page": 100, "page": page}
                if kind == "issues":
                    query.update(since=p["created_at"], sort="created", direction="desc")
                else:
                    query["head"] = repository.split("/")[0] + ":" + branch
                batch = request(f"/{kind}?{urlencode(query)}")
                matches = [
                    v
                    for v in batch
                    if marker in (v.get("body") or "")
                    and v.get("user", {}).get("login") == bot
                    and (kind != "issues" or "pull_request" not in v)
                ]
                if len(matches) > 1:
                    raise ConnectionFailure(
                        "Multiple matching GitHub objects need manual inspection."
                    )
                if matches:
                    return matches[0]
                if len(batch) < 100:
                    return None
            raise ConnectionFailure(
                "Too many GitHub results to reconcile safely. Inspect this request on GitHub."
            )

        if p["kind"] == "issue":
            if cp.get("issue_attempted"):
                existing = find_existing("issues")
                if existing:
                    return {
                        "url": f"https://github.com/{repository}/issues/{int(existing['number'])}",
                        "number": existing["number"],
                    }
                raise ConnectionFailure(
                    "GitHub has not confirmed the earlier issue request. "
                    "Check GitHub and reconcile again; DevLoop will not send it twice."
                )
            save(issue_attempted=True)
            result = request("/issues", {"title": p["title"], "body": body})
            return {
                "url": f"https://github.com/{repository}/issues/{int(result['number'])}",
                "number": result["number"],
            }

        base, branch = cp["base_sha"], "devloop/" + p["id"]
        if not base or repo.get("default_branch") != cp["base_branch"]:
            raise ConnectionFailure(
                "The default branch changed. Verify the repository and prepare a new request."
            )
        # Content-addressed trees/commits may safely be retried after a lost response.
        if not cp.get("commit"):
            head = request("/git/ref/heads/" + quote(cp["base_branch"], safe=""))
            if head["object"]["sha"] != base:
                raise ConnectionFailure(
                    "The base branch changed after review. "
                    "Verify GitHub access and prepare a new request."
                )
            base_commit = request("/git/commits/" + base)
            inventory = request("/git/trees/" + base_commit["tree"]["sha"] + "?recursive=1")
            if inventory.get("truncated"):
                raise ConnectionFailure(
                    "This repository is too large for a bounded file publication."
                )
            entries = {entry["path"]: entry for entry in inventory["tree"]}
            changes = []
            for change in p["files"]:
                parts = change["path"].split("/")
                for depth in range(1, len(parts)):
                    parent = entries.get("/".join(parts[:depth]))
                    if parent and parent["type"] != "tree":
                        raise ConnectionFailure(
                            "A file path crosses a symlink or non-directory. Choose a regular file."
                        )
                existing = entries.get(change["path"])
                if existing and (
                    existing["type"] != "blob" or existing["mode"] not in ("100644", "100755")
                ):
                    raise ConnectionFailure(
                        "Only regular text files can be replaced; "
                        "directories, symlinks and submodules are excluded."
                    )
                changes.append(
                    {
                        "path": change["path"],
                        "mode": existing["mode"] if existing else "100644",
                        "type": "blob",
                        "content": change["content"],
                    }
                )
            tree = request(
                "/git/trees",
                {
                    "base_tree": base_commit["tree"]["sha"],
                    "tree": changes,
                },
            )
            if tree["sha"] == base_commit["tree"]["sha"]:
                raise ConnectionFailure(
                    "These files are unchanged. Prepare a request with an actual change."
                )
            author = {
                "name": app["slug"] + "[bot]",
                "email": f"{app['id']}+{app['slug']}[bot]@users.noreply.github.com",
                "date": p["created_at"],
            }
            commit = request(
                "/git/commits",
                {
                    "message": p["title"] + "\n\n" + marker,
                    "tree": tree["sha"],
                    "parents": [base],
                    "author": author,
                    "committer": author,
                },
            )
            save(commit=commit["sha"], branch=branch)
        ref = request("/git/ref/heads/" + quote(branch, safe=""), missing_ok=True)
        if ref:
            if ref["object"]["sha"] != cp["commit"]:
                raise ConnectionFailure(
                    "The publication branch was changed on GitHub. Inspect it before continuing."
                )
        else:
            request("/git/refs", {"ref": "refs/heads/" + branch, "sha": cp["commit"]})
        save(branch_created=True)
        if cp.get("pr_attempted"):
            result = find_existing("pulls", branch)
            if not result:
                raise ConnectionFailure(
                    "GitHub has not confirmed the earlier PR request. "
                    "Check GitHub and reconcile again; DevLoop will not send it twice."
                )
            if (
                result.get("head", {}).get("sha") != cp["commit"]
                or result.get("base", {}).get("ref") != cp["base_branch"]
            ):
                raise ConnectionFailure(
                    "The existing pull request changed on GitHub. Inspect it manually."
                )
        else:
            save(pr_attempted=True)
            result = request(
                "/pulls",
                {
                    "title": p["title"],
                    "body": body,
                    "head": branch,
                    "base": cp["base_branch"],
                    "draft": True,
                    "maintainer_can_modify": False,
                },
            )
        return {
            "url": f"https://github.com/{repository}/pull/{int(result['number'])}",
            "number": result["number"],
            "branch": branch,
            "commit": cp["commit"],
        }
