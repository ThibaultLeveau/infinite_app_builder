"Fixed remote SSH recipe. Only validated static text is written; never execute target code."

import fcntl
import hashlib
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from uuid import UUID


def digest(files):
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()


def atomic(path, content, mode=0o600):
    if path.is_symlink():
        raise ValueError("Refusing a symbolic file")
    temporary = path.with_name(path.name + ".pending")
    fd = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, mode)
    with os.fdopen(fd, "w") as stream:
        stream.write(content)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def regular_directory(path):
    if not path.is_absolute() or path.resolve() != path:
        raise ValueError("Directory must be canonical, without symlink parents")
    if any(p.startswith(".") or p == "dev.thibault-leveau.com" for p in path.parts[1:]):
        raise ValueError("Reserved directory")


def release(data):
    project = str(UUID(data["project_id"]))
    revision = data["revision"]
    if not re.fullmatch(r"[a-f0-9]{40}", revision):
        raise ValueError("Invalid revision")
    root, base = Path(data["directory"]), Path(data["base_path"])
    regular_directory(root)
    regular_directory(base)
    if root == base or not root.is_relative_to(base):
        raise ValueError("Target must be a separate folder in the selected workspace")
    if not root.parent.is_dir():
        raise ValueError("The selected target parent must already exist")
    files = data["files"]
    if (
        not files.get("index.html")
        or len(files) > 2000
        or sum(len(c.encode()) for c in files.values()) > 32_000_000
        or digest(files) != data["source_digest"]
    ):
        raise ValueError("Candidate digest or size mismatch")
    for path, content in files.items():
        if (
            len(path) > 200
            or not re.fullmatch(r"[A-Za-z0-9_./-]+", path)
            or any(p in ("", ".", "..") or p.startswith((".", "_devloop")) for p in path.split("/"))
            or path.split("/")[0] in ("node_modules", "__pycache__", "_devloop")
            or path.rsplit(".", 1)[-1].lower()
            not in {
                "html",
                "css",
                "js",
                "mjs",
                "json",
                "md",
                "txt",
                "svg",
                "cjs",
                "glsl",
                "py",
                "sh",
                "toml",
                "yml",
                "yaml",
            }
            or len(content.encode()) > 4_000_000
        ):
            raise ValueError("Only bounded regular static source files may be deployed")
    if not 1024 <= data["port"] <= 65535:
        raise ValueError("Invalid loopback port")
    proxy_socket = data.get("proxy_socket", "")
    if proxy_socket:
        path = Path(proxy_socket)
        regular_directory(path)
        if not path.parent.is_dir() or path.suffix != ".sock" or len(proxy_socket) > 100:
            raise ValueError("Provision a canonical proxy socket directory first")
    marker = root / ".devloop-target.json"
    expected = {"project_id": project, "recipe": 1}
    if not marker.exists():
        if root.exists() and any(root.iterdir()):
            raise ValueError("Refusing to overwrite an existing non-DevLoop directory")
    elif marker.is_symlink() or json.loads(marker.read_text()) != expected:
        raise ValueError("Target folder belongs to a different project or recipe")
    current = root / "current"
    if data["action"] == "inspect":
        if current.exists() and not current.is_symlink():
            raise ValueError("Current release is not a symbolic link")
        previous = os.readlink(current) if current.is_symlink() else None
        if previous and (root / previous).resolve().parent != root / "releases":
            raise ValueError("Previous release is outside this target")
        return {"previous_release": previous}
    if data["action"] != "release" or "previous_release" not in data:
        raise ValueError("A saved preflight is required")
    root.mkdir(exist_ok=True)
    if not marker.exists():
        atomic(marker, json.dumps(expected))
    with (root / ".release.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        releases = root / "releases"
        releases.mkdir(exist_ok=True)
        if releases.is_symlink():
            raise ValueError("Refusing symbolic releases directory")
        destination = releases / revision
        manifest = {"revision": revision, "source_digest": data["source_digest"], "ready": True}
        if destination.exists():
            if (
                destination.is_symlink()
                or json.loads((destination / "_devloop-release.json").read_text()) != manifest
            ):
                raise ValueError("Existing release does not match the candidate")
            inventory = list(destination.rglob("*"))
            if any(path.is_symlink() for path in inventory) or {
                str(path.relative_to(destination)) for path in inventory if path.is_file()
            } != {*files, "_devloop-release.json"}:
                raise ValueError("Immutable release inventory was modified")
            for name, content in files.items():
                path = destination / name
                if path.is_symlink() or path.resolve() != path or path.read_text() != content:
                    raise ValueError("Immutable release was modified")
        else:
            pending = releases / (revision + ".pending")
            # A prior incomplete staging directory is never used as a release.
            if pending.exists():
                raise ValueError("Incomplete staging directory needs operator inspection")
            pending.mkdir(mode=0o700)
            for name, content in files.items():
                path = pending / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
                path.chmod(0o444)
            (pending / "_devloop-release.json").write_text(json.dumps(manifest))
            (pending / "_devloop-release.json").chmod(0o444)
            os.replace(pending, destination)
        server = root / ".devloop-server.py"
        server_source = data["server_source"]  # trusted packaged source, not a model output
        if server.exists() and (server.is_symlink() or server.read_text() != server_source):
            raise ValueError("Installed serving recipe differs; operator migration required")
        if not server.exists():
            atomic(server, server_source, 0o444)
        config = {"root": str(root), "port": data["port"], "proxy_socket": proxy_socket}
        config_file = root / ".devloop-server.json"
        if config_file.exists() and (
            config_file.is_symlink() or json.loads(config_file.read_text()) != config
        ):
            raise ValueError("Serving configuration changed; operator migration required")
        if not config_file.exists():
            atomic(config_file, json.dumps(config))
        unit_name = "devloop-target-" + project + ".service"
        unit = Path.home() / ".config/systemd/user" / unit_name
        unit.parent.mkdir(parents=True, exist_ok=True)

        # systemd ExecStart accepts JSON quoting. Escape specifiers and expansions.
        def quoted(value):
            return json.dumps(str(value).replace("%", "%%").replace("$", "$$"))

        unit_text = (
            "[Unit]\nDescription=DevLoop static application\n\n[Service]\n"
            "Type=simple\nExecStart=/usr/bin/python3 -I "
            + quoted(server)
            + " "
            + quoted(config_file)
            + "\nWorkingDirectory=/\nRestart=on-failure\n"
            "RestartSec=2\nUMask=0077\nNoNewPrivileges=true\n"
            "\n[Install]\nWantedBy=default.target\n"
        )
        if unit.exists() and (unit.is_symlink() or unit.read_text() != unit_text):
            raise ValueError("An existing service has a different recipe")
        if not unit.exists():
            if proxy_socket and os.path.lexists(proxy_socket):
                raise ValueError("The proxy socket already belongs to another service")
            # Refuse to take a listener already owned by another service.
            with socket.socket() as test:
                test.bind(("127.0.0.1", data["port"]))
            atomic(unit, unit_text)
        current_target = os.readlink(current) if current.is_symlink() else None
        previous = data["previous_release"]
        if current_target not in (previous, "releases/" + revision):
            raise ValueError("The target changed after the saved preflight")
        if current.exists() and not current.is_symlink():
            raise ValueError("Current release pointer is not a symbolic link")
        if previous and (root / previous).resolve().parent != releases:
            raise ValueError("Previous release is outside this target")

        def switch(target):
            link = root / "current.pending"
            if link.exists() or link.is_symlink():
                raise ValueError("Unconfirmed release switch needs operator inspection")
            link.symlink_to(target)
            os.replace(link, current)

        if current_target != "releases/" + revision:
            if previous:
                atomic(root / ".previous-release", previous)
            switch("releases/" + revision)
        environment = {
            "PATH": "/usr/local/bin:/usr/bin:/bin",
            "HOME": str(Path.home()),
            "XDG_RUNTIME_DIR": f"/run/user/{os.getuid()}",
        }
        try:
            for arguments in (["daemon-reload"], ["enable", unit_name], ["restart", unit_name]):
                subprocess.run(
                    ["systemctl", "--user", *arguments],
                    check=True,
                    capture_output=True,
                    timeout=10,
                    env=environment,
                )
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            for _ in range(20):
                try:
                    with opener.open(
                        f"http://127.0.0.1:{data['port']}/_devloop/health", timeout=1
                    ) as r:
                        if json.loads(r.read(2048)) == manifest:
                            with opener.open(
                                f"http://127.0.0.1:{data['port']}/", timeout=1
                            ) as page:
                                if page.read(4_000_001).decode() != files["index.html"]:
                                    raise ValueError(
                                        "Served index differs from the verified release"
                                    )
                            return {
                                **manifest,
                                "directory": str(root),
                                "port": data["port"],
                                "service": unit_name,
                                "previous_release": previous,
                            }
                except OSError:
                    pass
                time.sleep(0.25)
            raise ValueError("Deployed revision did not become ready")
        except Exception:
            if previous and previous != "releases/" + revision:
                switch(previous)
                subprocess.run(
                    ["systemctl", "--user", "restart", unit_name],
                    capture_output=True,
                    timeout=10,
                    env=environment,
                )
            elif not previous:
                subprocess.run(
                    ["systemctl", "--user", "stop", unit_name],
                    capture_output=True,
                    timeout=10,
                    env=environment,
                )
            raise


if __name__ == "__main__":
    try:
        raw = sys.stdin.buffer.read(48_000_001)
        if len(raw) > 48_000_000:
            raise ValueError("Release payload too large")
        print(json.dumps(release(json.loads(raw))))
    except Exception as error:
        message = (
            str(error) if isinstance(error, ValueError) else "Static release could not be verified."
        )
        print(json.dumps({"ready": False, "message": message}))
        raise SystemExit(1) from None
