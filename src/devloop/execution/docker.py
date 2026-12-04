"Trusted host broker. Every project command is an argument to an isolated container."

import json
import os
import selectors
import subprocess
from ipaddress import ip_address
from uuid import UUID, uuid4


class RunnerError(Exception):
    pass


def command(*args):
    return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=30)


def database_address(container_id):
    result = command("container", "inspect", container_id)
    if result.returncode:
        raise RunnerError("Database container unavailable")
    config = json.loads(result.stdout)[0]
    labels = config["Config"].get("Labels") or {}
    if labels.get("com.docker.compose.service") != "db":
        raise RunnerError("Expected the Compose database container")
    network = config["NetworkSettings"]["Networks"].get(
        labels.get("com.docker.compose.project", "") + "_database", {}
    )
    address = ip_address(network.get("IPAddress", ""))
    if not address.is_private or address.is_loopback or address.is_unspecified:
        raise RunnerError("Expected the private database bridge")
    return str(address)


class Sandbox:
    def __init__(self, image, pool):
        self.pool = pool
        result = command("image", "inspect", "--format", "{{.Id}}", image)
        self.image = result.stdout.strip()
        if result.returncode or not self.image.startswith("sha256:"):
            raise RunnerError("Runner image unavailable")
        self.sessions = set()

    def name(self, identity):
        return "devloop-sandbox-" + str(UUID(identity))

    def ensure(self, identity, files, progress):
        if identity in self.sessions:
            inspected = command("inspect", "--format", "{{.State.Running}}", self.name(identity))
            if inspected.returncode == 0 and inspected.stdout.strip() == "true":
                return
            self.remove(identity)
        result = command(
            "run",
            "-d",
            "--name",
            self.name(identity),
            "--label",
            f"devloop.sandbox={identity}",
            "--label",
            f"devloop.pool={self.pool}",
            "--init",
            "--network",
            "none",
            "--read-only",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges:true",
            "--pids-limit",
            "512",
            "--memory",
            "1536m",
            "--memory-swap",
            "1536m",
            "--cpus",
            "2",
            "--user",
            "10001:10001",
            "--tmpfs",
            "/work:rw,nosuid,nodev,size=256m,uid=10001,gid=10001",
            "--tmpfs",
            "/tmp:rw,nosuid,nodev,size=256m,uid=10001,gid=10001",
            "--log-driver",
            "none",
            self.image,
        )
        if result.returncode:
            raise RunnerError("Cannot create the isolated project container")
        self.inspect(identity)
        self.sessions.add(identity)
        result = self.invoke(
            identity, "/opt/sandbox_io.py", {"action": "restore", "files": files}, progress
        )
        if not result.get("success"):
            raise RunnerError("Cannot restore the saved workspace")

    def inspect(self, identity):
        result = command("inspect", self.name(identity))
        if result.returncode:
            raise RunnerError("Container isolation cannot be inspected")
        value = json.loads(result.stdout)[0]
        host, config = value["HostConfig"], value["Config"]
        if not (
            host["NetworkMode"] == "none"
            and host["ReadonlyRootfs"]
            and config["User"] == "10001:10001"
            and host["CapDrop"] == ["ALL"]
            and any("no-new-privileges" in p for p in host["SecurityOpt"])
            and not host.get("Privileged")
            and not host.get("Binds")
            and not host.get("Devices")
            and not host.get("PidMode")
            and not value["Mounts"]
            and host["Memory"] == 1536 * 1024 * 1024
            and host["PidsLimit"] == 512
            and set(host["Tmpfs"]) == {"/work", "/tmp"}
            and config["Labels"].get("devloop.pool") == self.pool
        ):
            raise RunnerError("The project container does not match the isolation contract")

    def invoke(self, identity, script, payload, progress):
        # script is selected by trusted code, never by target arguments.
        if script not in ("/opt/sandbox_io.py", "/opt/sandbox_command.py", "/opt/verify.py"):
            raise ValueError("Unknown sandbox protocol")
        proc = subprocess.Popen(
            ["docker", "exec", "-i", self.name(identity), "python", "-I", script],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        pending = memoryview(json.dumps(payload, ensure_ascii=False).encode())
        output = bytearray()
        try:
            os.set_blocking(proc.stdin.fileno(), False)
            with selectors.DefaultSelector() as selector:
                selector.register(proc.stdin, selectors.EVENT_WRITE)
                selector.register(proc.stdout, selectors.EVENT_READ)
                selector.register(proc.stderr, selectors.EVENT_READ)
                while selector.get_map():
                    progress()
                    for key, _ in selector.select(0.25):
                        if key.fileobj is proc.stdin:
                            try:
                                written = os.write(proc.stdin.fileno(), pending[:65536])
                            except BrokenPipeError:
                                pending = pending[:0]
                            else:
                                pending = pending[written:]
                            if not pending:
                                selector.unregister(proc.stdin)
                                proc.stdin.close()
                        else:
                            chunk = os.read(key.fileobj.fileno(), 65536)
                            if not chunk:
                                selector.unregister(key.fileobj)
                            elif key.fileobj is proc.stdout:
                                output.extend(chunk)
                                if len(output) > 48_000_000:
                                    raise RunnerError(
                                        "Sandbox artifact exceeds the transport bound"
                                    )
            proc.wait()
            try:
                result = json.loads(output)
                if not isinstance(result, dict):
                    raise ValueError()
                return result
            except ValueError:
                raise RunnerError("The sandbox stopped without a valid result") from None
        except BaseException:
            self.remove(identity)
            proc.kill()
            proc.wait()
            raise
        finally:
            for stream in (proc.stdin, proc.stdout, proc.stderr):
                if not stream.closed:
                    stream.close()

    def remove(self, identity):
        inspected = command("inspect", self.name(identity))
        if inspected.returncode:
            if "no such object:" not in inspected.stderr.casefold() and (
                "no such container:" not in inspected.stderr.casefold()
            ):
                raise RunnerError("Container cleanup cannot be confirmed")
        else:
            labels = json.loads(inspected.stdout)[0]["Config"].get("Labels", {})
            if labels.get("devloop.sandbox") != identity or labels.get("devloop.pool") != self.pool:
                raise RunnerError("Container belongs to another execution owner")
            if command("rm", "--force", self.name(identity)).returncode:
                raise RunnerError("Container cleanup failed")
        self.sessions.discard(identity)

    def cleanup(self):
        result = command(
            "ps",
            "-a",
            "--filter",
            f"label=devloop.pool={self.pool}",
            "--filter",
            "label=devloop.sandbox",
            "--format",
            '{{.Label "devloop.sandbox"}}',
        )
        if result.returncode:
            raise RunnerError("Cannot inventory owned containers")
        for identity in result.stdout.splitlines():
            self.remove(str(UUID(identity)))

    def probe(self):
        identity = str(uuid4())
        try:
            self.ensure(identity, {}, lambda: None)
            result = self.invoke(
                identity,
                "/opt/sandbox_command.py",
                {
                    "command": "test ! -e /var/run/docker.sock && test ! -e /home/deploy "
                    "&& test ! -e /var/lib/devloop-connections && test ! -e "
                    "/var/lib/devloop-github && test ! -w "
                    '/opt/sandbox_command.py && test -w /work && test "$(id '
                    '-u)" = 10001'
                },
                lambda: None,
            )
            if not result.get("success"):
                raise RunnerError("Effective isolation probe failed")
        finally:
            self.remove(identity)
