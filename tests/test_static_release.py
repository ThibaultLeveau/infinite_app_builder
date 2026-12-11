import json
import socket
import subprocess
import sys
import threading
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from uuid import uuid4

import pytest

from devloop.execution import static_release, static_server
from devloop.workflow.loop import digest


@pytest.fixture
def recipe(tmp_path, monkeypatch):
    home, base = tmp_path / "home", tmp_path / "workspace"
    home.mkdir()
    base.mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
    files = {"index.html": "<main>First synthetic release</main>"}
    data = {
        "project_id": str(uuid4()),
        "revision": "a" * 40,
        "files": files,
        "source_digest": digest(files),
        "directory": str(base / "target"),
        "base_path": str(base),
        "port": port,
        "proxy_socket": "",
        "server_source": Path(static_server.__file__).read_text(),
        "action": "inspect",
    }
    process, calls, state = [], [], {"fail_next": False}

    def control(arguments, **_):
        assert arguments[:2] == ["systemctl", "--user"]
        calls.append(arguments[2:])
        action = arguments[2]
        if action in ("restart", "stop"):
            if process:
                child = process.pop()
                child.terminate()
                child.wait(timeout=5)
            if state["fail_next"]:
                state["fail_next"] = False
                raise subprocess.CalledProcessError(1, arguments)
            if action == "restart":
                root = Path(data["directory"])
                process.append(
                    subprocess.Popen(
                        [
                            sys.executable,
                            "-I",
                            str(root / ".devloop-server.py"),
                            str(root / ".devloop-server.json"),
                        ],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                )
        return subprocess.CompletedProcess(arguments, 0)

    monkeypatch.setattr(static_release.subprocess, "run", control)
    yield data, calls, state
    for child in process:
        child.terminate()
        child.wait(timeout=5)


def deploy(data):
    before = static_release.release({**data, "action": "inspect"})
    return static_release.release({**data, **before, "action": "release"})


def test_static_release_serves_exact_revision_and_rolls_back(recipe):
    data, calls, state = recipe
    first = deploy(data)
    assert first["ready"] and first["revision"] == "a" * 40
    root = Path(data["directory"])
    assert root.joinpath("current").readlink() == Path("releases/" + "a" * 40)
    assert (root / "current/index.html").read_text() == data["files"]["index.html"]
    previous_files = data["files"]
    data.update(revision="b" * 40, files={"index.html": "<main>Second synthetic release</main>"})
    data["source_digest"] = digest(data["files"])
    state["fail_next"] = True
    with pytest.raises(subprocess.CalledProcessError):
        deploy(data)
    assert (root / "current/index.html").read_text() == previous_files["index.html"]
    assert (root / ".previous-release").read_text() == "releases/" + "a" * 40
    second = deploy(data)
    assert second["previous_release"] == "releases/" + "a" * 40
    assert (root / "current/index.html").read_text() == data["files"]["index.html"]
    assert (root / "releases" / ("a" * 40) / "index.html").exists()
    assert any(c[0] == "enable" for c in calls)


def test_release_rejects_existing_directory_escape_symlink_and_changed_artifact(recipe, tmp_path):
    data, _, _ = recipe
    root = Path(data["directory"])
    root.mkdir()
    existing = root / "unrelated.txt"
    existing.write_text("Preserve this")
    with pytest.raises(ValueError, match="existing"):
        deploy(data)
    assert existing.read_text() == "Preserve this"
    existing.unlink()
    escaped = {**data, "directory": str(tmp_path / "outside")}
    with pytest.raises(ValueError, match="separate folder"):
        deploy(escaped)
    with pytest.raises(ValueError, match="static source"):
        evil = {"../outside.html": "bad", "index.html": "okay"}
        deploy({**data, "files": evil, "source_digest": digest(evil)})
    deploy(data)
    extra = root / "current/unverified.js"
    extra.write_text("unverified")
    with pytest.raises(ValueError, match="inventory"):
        deploy(data)
    extra.unlink()
    (root / "current/index.html").chmod(0o644)
    (root / "current/index.html").write_text("Modified")
    with pytest.raises(ValueError, match="modified"):
        deploy(data)


def test_release_recovers_saved_previous_pointer_after_interrupted_switch(recipe):
    data, _, _ = recipe
    deploy(data)
    old = "releases/" + data["revision"]
    data.update(revision="d" * 40, files={"index.html": "<main>Recovered</main>"})
    data["source_digest"] = digest(data["files"])
    result = deploy(data)
    # A lost SSH response reuses the saved preflight, preserving rollback information.
    again = static_release.release({**data, "action": "release", "previous_release": old})
    assert again == result
    manifest = json.loads((Path(data["directory"]) / "current/_devloop-release.json").read_text())
    assert manifest["source_digest"] == data["source_digest"]


def test_static_unix_listener_queues_browser_asset_burst(tmp_path):
    class AssetHandler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            body = b"console.log('loaded');"
            self.send_response(200)
            self.send_header("Content-Type", "text/javascript")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    path = str(tmp_path / "burst.sock")
    with static_server.UnixHTTPServer(path, AssetHandler) as server, ExitStack() as stack:
        clients = []
        # Queue before accepting: deterministic reproduction of simultaneous proxy
        # dials, without relying on machine speed or a probabilistic load test.
        for _ in range(64):
            client = stack.enter_context(socket.socket(socket.AF_UNIX, socket.SOCK_STREAM))
            client.setblocking(False)
            client.connect(path)
            clients.append(client)
        worker = threading.Thread(target=server.serve_forever)
        worker.start()
        try:
            for client in clients:
                client.settimeout(5)
                client.sendall(b"GET /src/boot.js HTTP/1.0\r\nHost: localhost\r\n\r\n")
            for client in clients:
                response = b""
                while chunk := client.recv(4096):
                    response += chunk
                assert response.startswith(b"HTTP/1.0 200")
                assert b"Content-Type: text/javascript" in response
                assert response.endswith(b"console.log('loaded');")
        finally:
            server.shutdown()
            worker.join(timeout=5)
