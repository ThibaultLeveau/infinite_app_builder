"""Private GitHub App owned exclusively by the trusted publisher."""

import base64
import hmac
import json
import secrets
import time
from urllib.parse import quote, urlsplit

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

from devloop.integrations.common import ConnectionFailure, connected, github_request

PERMISSIONS = {"contents": "write", "issues": "write", "pull_requests": "write", "metadata": "read"}


def encoded(value):
    return base64.urlsafe_b64encode(value).rstrip(b"=")


def app_token(app):
    header = encoded(b'{"alg":"RS256","typ":"JWT"}')
    payload = encoded(
        json.dumps(
            {"iat": int(time.time()) - 60, "exp": int(time.time()) + 300, "iss": str(app["id"])}
        ).encode()
    )
    content = header + b"." + payload
    key = serialization.load_pem_private_key(app["pem"].encode(), password=None)
    signature = key.sign(content, padding.PKCS1v15(), hashes.SHA256())
    return (content + b"." + encoded(signature)).decode()


def install_url(app):
    slug = app["slug"]
    if not slug or any(c not in "abcdefghijklmnopqrstuvwxyz0123456789-" for c in slug):
        raise ConnectionFailure("GitHub returned an invalid App identity. Reconnect to continue.")
    return f"https://github.com/apps/{slug}/installations/new"


class GitHub:
    def __init__(self, store, base_url, request=github_request):
        self.store, self.base_url, self.request = store, base_url, request

    def run(self, job, progress):
        action, inputs = job["action"], job["inputs"]
        if action in ("cancel", "disconnect"):
            self.store.delete("github-pending.json")
            if action == "disconnect":
                self.store.delete("github.json")
            return {
                "status": "disconnected",
                "message": (
                    "Disconnected here. Uninstall the DevLoop App in GitHub Settings "
                    "to revoke it there."
                    if action == "disconnect"
                    else "Setup cancelled. You can connect again."
                ),
            }
        if action == "start":
            existing = self.store.load("github.json")
            if existing:
                return self.install(existing)
            state = secrets.token_urlsafe(32)
            self.store.save("github-pending.json", {"state": state, "expires": time.time() + 900})
            owner = inputs.get("owner", "")
            path = f"organizations/{owner}/settings/apps/new" if owner else "settings/apps/new"
            manifest = {
                "name": "DevLoop-" + secrets.token_hex(4),
                "url": self.base_url,
                "redirect_url": self.base_url + "/settings/connect/github/return",
                "public": False,
                # GitHub requires the nested URL even with webhook delivery disabled.
                "hook_attributes": {"url": self.base_url, "active": False},
                "default_permissions": PERMISSIONS,
                "default_events": [],
                "description": (
                    "Create issues, commits and draft pull requests from your DevLoop workspace."
                ),
            }
            return {
                "status": "needs_action",
                "message": "Continue on GitHub to create your private App.",
                "challenge": {
                    "type": "github_manifest",
                    "url": f"https://github.com/{path}?state={state}",
                    "manifest": json.dumps(manifest),
                },
            }
        if action == "complete":
            values = self.store.unseal(job["sealed_input"])
            pending = self.store.load("github-pending.json")
            if (
                not pending
                or pending["expires"] < time.time()
                or not hmac.compare_digest(pending["state"], values["state"])
            ):
                raise ConnectionFailure(
                    "GitHub setup expired or belongs to another attempt. Start again."
                )
            # Consume before exchange; an ambiguous failure requires an explicit restart.
            self.store.delete("github-pending.json")
            app = self.request(
                f"/app-manifests/{quote(values['code'], safe='')}/conversions", body={}
            )
            if (
                any(app.get("permissions", {}).get(k) != v for k, v in PERMISSIONS.items())
                or any(
                    v == "write" and k not in PERMISSIONS
                    for k, v in app.get("permissions", {}).items()
                )
                or app.get("public") is True
            ):
                raise ConnectionFailure(
                    "This App requests unexpected permissions. Remove it in GitHub and retry."
                )
            saved = {k: app[k] for k in ("id", "slug", "pem", "owner")}
            self.store.save("github.json", saved)
            return self.install(saved)
        app = self.store.load("github.json")
        if not app:
            raise ConnectionFailure("Connect your GitHub account first.")
        jwt = app_token(app)
        identity = self.request("/app", jwt)
        if identity["id"] != app["id"]:
            raise ConnectionFailure("GitHub App identity changed. Reconnect to continue.")
        progress.check()
        installations = self.request("/app/installations?per_page=100", jwt)
        installation = next(
            (
                i
                for i in installations
                if i["account"]["id"] == app["owner"]["id"] and not i.get("suspended_at")
            ),
            None,
        )
        if not installation:
            raise ConnectionFailure(
                "Install your DevLoop App on selected repositories, then check access again."
            )
        progress.check()
        token = self.request(
            f"/app/installations/{int(installation['id'])}/access_tokens",
            jwt,
            body={"permissions": {"contents": "read", "metadata": "read"}},
        )["token"]
        repositories = []
        for page in range(1, 11):
            progress.check()
            batch = self.request(f"/installation/repositories?per_page=100&page={page}", token)
            for repo in batch["repositories"]:
                if repo["full_name"].casefold() != "thibaultleveau/infinite_app_builder":
                    repositories.append({"name": repo["full_name"], "private": repo["private"]})
            if len(batch["repositories"]) < 100:
                break
        else:
            raise ConnectionFailure(
                "Select fewer than 1,000 repositories in the GitHub App installation."
            )
        selected = inputs.get("repository", "")
        if selected and selected not in {r["name"] for r in repositories}:
            raise ConnectionFailure(
                "This repository is no longer accessible. Choose from the verified list."
            )
        selected_details = {}
        if selected:
            progress.check()
            selected_repo = self.request(f"/repos/{selected}", token)
            if selected_repo["full_name"].casefold() != selected.casefold():
                raise ConnectionFailure("Repository identity changed. Choose it again.")
            default_branch = selected_repo.get("default_branch")
            # Empty repositories can receive issues but require an initial commit for PRs.
            base_sha = None
            if default_branch:
                progress.check()
                head = self.request(
                    f"/repos/{selected}/git/ref/heads/{quote(default_branch, safe='')}",
                    token,
                    missing_ok=True,
                )
                base_sha = head["object"]["sha"] if head else None
            selected_details = {
                "repository_id": selected_repo["id"],
                "default_branch": default_branch,
                "base_sha": base_sha,
            }
        permissions = installation.get("permissions", {})
        write_access = all(permissions.get(k) == v for k, v in PERMISSIONS.items())
        details = {
            **selected_details,
            "installation_id": installation["id"],
            "write_access": write_access,
            "account": app["owner"]["login"],
            "repositories": repositories,
            "repository": selected,
            "permissions": "Issues, contents and pull requests: write"
            if write_access
            else "Write permissions need approval in GitHub",
            "manage_url": "https://github.com/settings/installations",
        }
        return connected(details)

    @staticmethod
    def install(app):
        url = install_url(app)
        assert urlsplit(url).hostname == "github.com"
        return {
            "status": "needs_action",
            "message": "Choose which repositories DevLoop can publish to.",
            "details": {"account": app["owner"]["login"]},
            "challenge": {"type": "github_install", "url": url},
        }
