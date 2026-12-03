"""Static target publication, reconciliation and exact-revision release gates.

Only the publisher constructs this adapter. No installation token leaves it.
"""

import base64
import re
from urllib.parse import quote, urlencode

from devloop.agents.development import source_path
from devloop.integrations.common import ConnectionFailure, github_request
from devloop.integrations.github import PERMISSIONS, app_token
from devloop.workflow.development import digest, sha

LIVE_PERMISSIONS = {**PERMISSIONS, "checks": "read", "statuses": "read"}
BOOTSTRAP = "# Application\n\nDevelopment managed by DevLoop through reviewed pull requests.\n"


def fail(message):
    raise ConnectionFailure(message)


class GitHubDevelopment:
    def __init__(self, store, request=github_request):
        self.store, self.request = store, request

    def run(self, claim, progress):
        cycle, job = claim["cycle"], claim["job"]
        context, config = cycle["context"], cycle["config"]
        cp = dict(job["checkpoint"])
        repository, identity = config["repository"], config["repository_id"]
        if (
            not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository)
            or repository.casefold() == "thibaultleveau/infinite_app_builder"
        ):
            fail("Select a separate application repository.")
        app = self.store.load("github.json")
        if not app:
            fail("Connect GitHub before starting development.")
        jwt, root = app_token(app), f"/repos/{repository}"
        progress.check()
        installation = self.request(root + "/installation", jwt)
        if (
            installation["account"]["id"] != app["owner"]["id"]
            or installation.get("suspended_at")
            or any(
                installation.get("permissions", {}).get(k) not in (v, "write")
                for k, v in LIVE_PERMISSIONS.items()
            )
        ):
            fail(
                "Verify installation access, including at least read access to Checks and "
                "Commit statuses. Save the App permissions and approve the installation update."
            )
        if context.get("installation_id", installation["id"]) != installation["id"]:
            fail("The selected installation changed during this cycle.")
        progress.check()
        # A write grant includes read access; the issued token still requests the minimum.
        token = self.request(
            f"/app/installations/{installation['id']}/access_tokens",
            jwt,
            body={"repository_ids": [identity], "permissions": LIVE_PERMISSIONS},
        )["token"]

        def request(path, body=None, **options):
            progress.check()
            return self.request(root + path, token, body=body, **options)

        def save(**values):
            cp.update(values)
            progress.save(cp.copy())

        repo = request("")
        if (
            repo["id"] != identity
            or repo["full_name"].casefold() != repository.casefold()
            or repo.get("archived")
            or repo.get("disabled")
        ):
            fail("The selected repository identity or write availability changed.")
        base_branch = context.get("base_branch", repo["default_branch"])
        if base_branch != repo["default_branch"]:
            fail("The default branch changed; stop and start a fresh cycle.")
        base_path = "/git/ref/heads/" + quote(base_branch, safe="")
        marker = f"<!-- devloop-cycle:{cycle['id']} -->"
        bot = app["slug"] + "[bot]"

        def pages(path, field=None):
            values = []
            for page in range(1, 11):
                batch = request(path + ("&" if "?" in path else "?") + f"per_page=100&page={page}")
                batch = batch[field] if field else batch
                values.extend(batch)
                if len(batch) < 100:
                    return values
            fail("The repository exceeds the bounded reconciliation limit.")

        def existing(kind, branch=None):
            query = {"state": "all", "sort": "created", "direction": "desc"}
            if branch:
                query["head"] = repository.split("/")[0] + ":" + branch
            else:
                query["since"] = cycle["created_at"]
            matches = [
                v
                for v in pages(f"/{kind}?{urlencode(query)}")
                if marker in (v.get("body") or "")
                and v.get("user", {}).get("login") == bot
                and (kind != "issues" or "pull_request" not in v)
            ]
            if len(matches) > 1:
                fail("Multiple GitHub objects match this cycle. Inspect them before continuing.")
            return matches[0] if matches else None

        def source(revision):
            commit = request("/git/commits/" + sha(revision))
            tree = request("/git/trees/" + sha(commit["tree"]["sha"]) + "?recursive=1")
            if tree.get("truncated") or len(tree["tree"]) > 300:
                fail("This repository is too large for the static application recipe.")
            files, size = {}, 0
            for entry in tree["tree"]:
                if entry["type"] == "tree":
                    continue
                try:
                    source_path(entry["path"])
                except ValueError:
                    fail("This recipe supports regular static application files only.")
                if entry["type"] != "blob" or entry["mode"] != "100644":
                    fail("Executable files, symlinks and submodules are outside this recipe.")
                if entry.get("size", 0) > 65536:
                    fail("A source file exceeds the 64 KiB static recipe limit.")
                blob = request("/git/blobs/" + sha(entry["sha"]))
                if blob.get("encoding") != "base64":
                    fail("GitHub returned an unsupported source encoding.")
                try:
                    content = base64.b64decode(blob["content"]).decode("utf-8")
                except (ValueError, UnicodeError):
                    fail("Only UTF-8 static source files are supported.")
                size += len(content.encode())
                if len(content.encode()) > 65536 or size > 1_000_000 or len(files) >= 150:
                    fail("The application exceeds the bounded static recipe limit.")
                files[entry["path"]] = content
            return files, commit["tree"]["sha"]

        def base_unchanged():
            if request(base_path)["object"]["sha"] != context["base_sha"]:
                fail("The base branch changed. Stop and start a cycle against the new revision.")

        stage = job["stage"]
        if stage == "snapshot":
            head = request(base_path, missing_ok=True)
            if not head:
                if cp.get("bootstrap_attempted"):
                    fail("The initial commit is unconfirmed. Reconcile after checking GitHub.")
                save(bootstrap_attempted=True)
                request(
                    "/contents/README.md",
                    {
                        "message": "Initialize application for DevLoop pull requests",
                        "content": base64.b64encode(BOOTSTRAP.encode()).decode(),
                        "branch": base_branch,
                    },
                    method="PUT",
                )
                head = request(base_path)
            files, tree = source(head["object"]["sha"])
            if cp.get("bootstrap_attempted") and files != {"README.md": BOOTSTRAP}:
                fail("The initial repository changed during initialization. Inspect it first.")
            issues = pages("/issues?state=open")
            return {
                "repository_id": identity,
                "installation_id": installation["id"],
                "base_branch": base_branch,
                "base_sha": sha(head["object"]["sha"]),
                "base_tree": tree,
                "source": files,
                "open_issues": [
                    {
                        "number": i["number"],
                        "title": i["title"],
                        "body": (i.get("body") or "")[:4000],
                    }
                    for i in issues
                    if "pull_request" not in i
                ][:50],
            }
        if stage == "issue":
            if cp.get("attempted"):
                issue = existing("issues")
                if not issue:
                    fail("The earlier issue request is unconfirmed; it will not be sent twice.")
            else:
                analysis = context["analyse"]
                save(attempted=True)
                issue = request(
                    "/issues",
                    {
                        "title": analysis["title"],
                        "body": analysis["evidence"]
                        + "\n\n"
                        + analysis["objective_progress"]
                        + "\n\nAcceptance criteria:\n"
                        + "\n".join("- " + v for v in analysis["acceptance_criteria"])
                        + "\n\n"
                        + marker,
                    },
                )
            return {
                "number": issue["number"],
                "url": f"https://github.com/{repository}/issues/{int(issue['number'])}",
            }
        branch = "devloop/" + cycle["id"]
        ref_path = "/git/ref/heads/" + quote(branch, safe="")
        if stage == "branch":
            base_unchanged()
            ref = request(ref_path, missing_ok=True)
            if not ref:
                # The unique ref is itself an idempotency key; never overwrite another head.
                request("/git/refs", {"ref": "refs/heads/" + branch, "sha": context["base_sha"]})
            elif ref["object"]["sha"] != context["base_sha"]:
                fail("The cycle branch changed. Inspect it before continuing.")
            return {"branch": branch, "base_sha": context["base_sha"]}
        if stage == "publish":
            if (
                context.get("verify", {}).get("passed") is not True
                or context.get("review", {}).get("passed") is not True
                or context["verify"].get("source_digest") != digest(context["candidate"])
                or context["candidate_digest"] != digest(context["candidate"])
            ):
                fail("Publication requires passing verification and review of this candidate.")
            base_unchanged()
            if not cp.get("commit"):
                # Entire bounded candidate tree: no inherited untested files or executable modes.
                tree = request(
                    "/git/trees",
                    {
                        "tree": [
                            {"path": path, "mode": "100644", "type": "blob", "content": value}
                            for path, value in sorted(context["candidate"].items())
                        ]
                    },
                )
                author = {
                    "name": bot,
                    "email": f"{app['id']}+{bot}@users.noreply.github.com",
                    "date": cycle["created_at"],
                }
                commit = request(
                    "/git/commits",
                    {
                        "message": context["analyse"]["title"] + "\n\n" + marker,
                        "tree": tree["sha"],
                        "parents": [context["base_sha"]],
                        "author": author,
                        "committer": author,
                    },
                )
                save(commit=sha(commit["sha"]), tree=sha(tree["sha"]))
            ref = request(ref_path)
            if ref["object"]["sha"] == context["base_sha"]:
                request(
                    "/git/refs/heads/" + quote(branch, safe=""),
                    {"sha": cp["commit"], "force": False},
                    method="PATCH",
                )
            elif ref["object"]["sha"] != cp["commit"]:
                fail("The candidate branch changed; DevLoop will not overwrite it.")
            if cp.get("pr_attempted"):
                pr = existing("pulls", branch)
                if not pr:
                    fail("The earlier pull request is unconfirmed; it will not be sent twice.")
            else:
                save(pr_attempted=True)
                verification = context["verify"]
                pr = request(
                    "/pulls",
                    {
                        "title": context["analyse"]["title"],
                        "head": branch,
                        "base": base_branch,
                        "draft": False,
                        "maintainer_can_modify": False,
                        "body": context["develop"]["summary"]
                        + f"\n\nCloses #{int(context['issue']['number'])}."
                        + f"\n\nVerification: {verification['tests_passed']} tests passed; "
                        "browser checks passed. Model review has no unresolved findings."
                        + "\n\nCandidate digest: `"
                        + context["candidate_digest"]
                        + "`."
                        + "\n\n"
                        + marker,
                    },
                )
            if (
                pr["head"]["sha"] != cp["commit"]
                or pr["base"]["ref"] != base_branch
                or pr["head"]["repo"]["id"] != identity
            ):
                fail("The published pull request no longer matches the verified candidate.")
            return {
                "number": pr["number"],
                "head_sha": cp["commit"],
                "tree": cp["tree"],
                "source_digest": context["candidate_digest"],
                "url": f"https://github.com/{repository}/pull/{int(pr['number'])}",
            }
        if stage != "merge":
            fail("Unsupported GitHub development stage.")
        publication = context["publish"]
        pr_path = f"/pulls/{int(publication['number'])}"
        pr = request(pr_path)
        expected = publication["head_sha"]
        if (
            pr["head"]["sha"] != expected
            or pr["base"]["ref"] != base_branch
            or pr["head"]["repo"]["id"] != identity
        ):
            fail("The pull request changed after verification; inspect it before continuing.")

        def merged_result(value):
            merged = sha(value["merge_commit_sha"])
            files, tree = source(merged)
            if tree != publication["tree"] or digest(files) != context["candidate_digest"]:
                fail("The merged tree differs from the verified candidate. Deployment is blocked.")
            if request(base_path)["object"]["sha"] != merged:
                fail("The default branch advanced after merging. Start a fresh cycle.")
            return {
                "head_sha": expected,
                "merge_sha": merged,
                "merged": True,
                "checks_passed": True,
                "checks": cp["gates"],
            }

        if pr.get("merged"):
            if not cp.get("merge_attempted") or not cp.get("gates"):
                fail("This pull request was merged outside the saved release decision.")
            return merged_result(pr)
        if cp.get("merge_attempted"):
            fail("The merge outcome is unconfirmed. Reconcile after GitHub confirms its result.")
        if pr["state"] != "open" or pr.get("draft"):
            fail("The pull request is closed or a draft. Inspect it before continuing.")
        base_unchanged()
        checks = pages(f"/commits/{expected}/check-runs?filter=latest", "check_runs")
        statuses = request(f"/commits/{expected}/status?per_page=100")
        if statuses.get("total_count", 0) > 100:
            fail("Too many commit statuses to verify this release safely.")
        latest_reviews = {}
        for review in pages(pr_path + "/reviews"):
            if review["state"] not in ("COMMENTED", "PENDING"):
                latest_reviews[review["user"]["id"]] = review["state"]
        if any(
            c.get("conclusion")
            in ("failure", "cancelled", "timed_out", "action_required", "stale", "startup_failure")
            for c in checks
        ) or any(s["state"] in ("error", "failure") for s in statuses["statuses"]):
            fail("GitHub checks failed on the exact candidate revision.")
        if (
            any(
                c.get("status") != "completed"
                or c.get("conclusion") not in ("success", "neutral", "skipped")
                for c in checks
            )
            or any(s["state"] != "success" for s in statuses["statuses"])
            or "CHANGES_REQUESTED" in latest_reviews.values()
            or pr.get("mergeable") is not True
            or pr.get("mergeable_state") != "clean"
        ):
            return {"head_sha": expected, "pending": True}
        gates = {
            "head_sha": expected,
            "check_runs": len(checks),
            "statuses": len(statuses["statuses"]),
            "mergeable_state": "clean",
        }
        save(gates=gates, merge_attempted=True)
        result = request(
            pr_path + "/merge", {"sha": expected, "merge_method": "squash"}, method="PUT"
        )
        if result.get("merged") is not True:
            fail("GitHub did not accept the merge. Branch protection is never bypassed.")
        return merged_result(request(pr_path))
