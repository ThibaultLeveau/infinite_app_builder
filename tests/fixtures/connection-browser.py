"""Disposable browser harness. Synthetic providers are never packaged or selectable at runtime."""

import base64
import hashlib
import shutil
import sys
from pathlib import Path

import uvicorn
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519
from sqlalchemy.engine import make_url

from devloop import connector
from devloop.integrations.codex import Codex
from devloop.integrations.github import GitHub
from devloop.integrations.secrets import PrivateStore
from devloop.integrations.ssh import SSH
from devloop.settings import Settings
from devloop.web.app import create_app

settings = Settings(_env_file=None)
assert settings.environment == "test"
assert make_url(settings.database_url.get_secret_value()).database == "devloop_test"
assert settings.public_base_url == "http://127.0.0.1:18719"
assert str(settings.connection_state_dir).startswith("/tmp/devloop-9-browser-")
if sys.argv[1] == "web":
    uvicorn.run(create_app(settings), host="127.0.0.1", port=18719, access_log=False)
    raise SystemExit(0)

store = PrivateStore(settings.connection_state_dir)
sys.path.insert(0, str(Path(__file__).parent.parent))
from github_fixture import SyntheticGitHub  # noqa: E402

from devloop import publisher  # noqa: E402
from devloop.integrations.publishing import GitHubPublishing  # noqa: E402

api = SyntheticGitHub()
if sys.argv[1] == "publisher":
    publisher.GitHub = lambda store, base: GitHub(store, base, api.request)
    publisher.GitHubPublishing = lambda store: GitHubPublishing(store, api.request)
    publisher.main()
    raise SystemExit(0)


public = (
    ed25519.Ed25519PrivateKey.generate()
    .public_key()
    .public_bytes(serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH)
)
fingerprint = "SHA256:" + base64.b64encode(
    hashlib.sha256(base64.b64decode(public.split()[1])).digest()
).decode().rstrip("=")
store.save("browser-fixture.json", {"fingerprint": fingerprint})


def execute(args, **kwargs):
    if args[0] == "ssh" and args[args.index("-l") + 1] == "unauthorized":
        return 255, b"Permission denied (publickey)."
    if args[0] == "ssh" and "devloop-list" in args[-1]:
        import shlex

        path = shlex.split(args[-1])[-1]
        if path not in ("/srv/synthetic", "/srv/synthetic/project with spaces"):
            return 23, b""
        children = ["/srv/synthetic/project with spaces"] if path == "/srv/synthetic" else []
        return 0, (
            "\0".join(["DEVLOOP_DIRECTORIES", "/srv/synthetic", path, *children, ""])
        ).encode()
    return (0, b"server " + public + b"\n" if args[0] == "ssh-keyscan" else b"DEVLOOP_SSH_READY\n")


executable = store.path("synthetic-codex")
shutil.copyfile(Path(__file__).with_name("codex-protocol.py"), executable)
executable.chmod(0o700)
home = store.path("codex-home")
home.mkdir(mode=0o700, exist_ok=True)
(home / "slow-login").touch()


class BrowserCodex(Codex):
    def run(self, job, progress):
        if job["action"] == "start":
            home = self.store.path("codex-home")
            home.mkdir(mode=0o700, exist_ok=True)
            (home / "slow-login").touch()
        return super().run(job, progress)


connector.Codex = lambda store: BrowserCodex(store, str(executable))
connector.SSH = lambda store: SSH(store, execute=execute, resolve=lambda _: "203.0.113.1")
connector.main()
