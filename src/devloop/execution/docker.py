"""Host-side container broker; never executes target commands on the host."""

import json
import os
import selectors
import subprocess
import time
from ipaddress import ip_address
from uuid import UUID, uuid4


class RunnerError(Exception):
    pass


def database_address(container_id):
    """Resolve only this Compose database's private bridge, without publishing a port."""
    inspected = DockerRunner.command("container", "inspect", container_id)
    if inspected.returncode:
        raise RunnerError("The database container is unavailable")
    config = json.loads(inspected.stdout)[0]
    labels = config["Config"].get("Labels") or {}
    if labels.get("com.docker.compose.service") != "db":
        raise RunnerError("The configured container is not a Compose database")
    network_name = labels.get("com.docker.compose.project", "") + "_database"
    network = config["NetworkSettings"]["Networks"].get(network_name)
    if not network or not network.get("IPAddress"):
        raise RunnerError("The project database bridge address is unavailable")
    address = ip_address(network["IPAddress"])
    if not address.is_private or address.is_loopback or address.is_unspecified:
        raise RunnerError("The database bridge must use a private address")
    return str(address)


class DockerRunner:
    def __init__(self, image, pool, timeout=60):
        self.pool, self.timeout = pool, timeout
        result = self.command("image", "inspect", "--format", "{{.Id}}", image)
        self.image = result.stdout.strip()
        if result.returncode or not self.image.startswith("sha256:"):
            raise RunnerError("The configured runner image is unavailable")

    @staticmethod
    def command(*args):
        return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=30)

    @staticmethod
    def name(attempt_id):
        return "devloop-job-" + str(UUID(attempt_id))

    def create(self, attempt_id, *, static=False):
        name = self.name(attempt_id)
        result = self.command(
            "create",
            "--name",
            name,
            "--label",
            f"devloop.attempt={attempt_id}",
            "--label",
            f"devloop.pool={self.pool}",
            "--init",
            "--interactive",
            "--network",
            "none",
            "--read-only",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges:true",
            "--pids-limit",
            "128" if static else "64",
            "--memory",
            "768m" if static else "128m",
            "--memory-swap",
            "768m" if static else "128m",
            "--cpus",
            "1" if static else "0.5",
            "--user",
            "10001:10001",
            "--tmpfs",
            "/work:rw,nosuid,nodev,size=16m,uid=10001,gid=10001",
            "--tmpfs",
            f"/tmp:rw,nosuid,nodev,size={'128m' if static else '16m'},uid=10001,gid=10001",
            "--log-driver",
            "none",
            self.image,
        )
        if result.returncode:
            raise RunnerError("Could not create an isolated job container")
        return name

    def remove(self, attempt_id):
        name = self.name(attempt_id)
        inspected = self.command(
            "container", "inspect", "--format", '{{index .Config.Labels "devloop.attempt"}}', name
        )
        if inspected.returncode:
            if "No such container" in inspected.stderr or "No such object" in inspected.stderr:
                return True
            raise RunnerError("Container engine unavailable; capacity remains occupied")
        if inspected.stdout.strip() != attempt_id:
            raise RunnerError("Refusing to remove a container with different ownership")
        removed = self.command("rm", "--force", name)
        if (
            removed.returncode
            and "No such container" not in removed.stderr
            and "No such object" not in removed.stderr
        ):
            raise RunnerError("Container cleanup unconfirmed; capacity remains occupied")
        return True

    def containers(self):
        result = self.command(
            "ps",
            "--all",
            "--filter",
            f"label=devloop.pool={self.pool}",
            "--format",
            '{{.Label "devloop.attempt"}}',
        )
        if result.returncode:
            raise RunnerError("Container inventory unavailable")
        return [str(UUID(value)) for value in result.stdout.splitlines() if value]

    def execute(self, attempt_id, payload, renew, stop):
        static = payload.get("role") == "static" or payload.get("static_probe") is True
        name = self.create(attempt_id, static=static)
        if not renew() or stop.is_set():
            raise RunnerError("Execution lease is no longer owned")
        proc = subprocess.Popen(
            ["docker", "start", "--attach", "--interactive", name],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        output = bytearray()
        started = last_renew = time.monotonic()
        try:
            pending = memoryview(json.dumps(payload).encode())
            if len(pending) > 1_500_000:
                raise RunnerError("Job input limit reached")
            os.set_blocking(proc.stdin.fileno(), False)
            with selectors.DefaultSelector() as selector:
                selector.register(proc.stdout, selectors.EVENT_READ)
                selector.register(proc.stdin, selectors.EVENT_WRITE)
                while True:
                    clock = time.monotonic()
                    if stop.is_set() or clock - started > (120 if static else self.timeout):
                        raise RunnerError("Job cancelled or execution time limit reached")
                    if clock - last_renew >= 2:
                        if not renew():
                            raise RunnerError("Execution lease is no longer owned")
                        last_renew = clock
                    for key, _ in selector.select(0.2):
                        if key.fileobj is proc.stdin:
                            written = os.write(proc.stdin.fileno(), pending[:8192])
                            pending = pending[written:]
                            if not pending:
                                selector.unregister(proc.stdin)
                                proc.stdin.close()
                            continue
                        chunk = os.read(key.fileobj.fileno(), 8192)
                        if chunk:
                            output.extend(chunk)
                            if len(output) > (1024 * 1024 if static else 128 * 1024):
                                raise RunnerError("Job output limit reached")
                        else:
                            proc.wait(timeout=5)
                            if proc.returncode:
                                raise RunnerError("Isolated job exited unsuccessfully")
                            return output.decode()
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=5)
            proc.stdout.close()
            if not proc.stdin.closed:
                proc.stdin.close()

    def verify_isolation(self, stop, *, static=False):
        identity = str(uuid4())
        try:
            # Probe the same resource profile used by real target tests as well.
            result = json.loads(
                self.execute(
                    identity, {"role": "probe", "static_probe": static}, lambda: True, stop
                )
            )
            if result != {"isolated": True}:
                raise RunnerError("Runner isolation probe failed")
            inspected = self.command("inspect", self.name(identity))
            config = json.loads(inspected.stdout)[0]
            host = config["HostConfig"]
            if (
                host["NetworkMode"] != "none"
                or host.get("Binds")
                or not host["ReadonlyRootfs"]
                or host["Privileged"]
                or host["Memory"] != (768 if static else 128) * 1024 * 1024
                or host["PidsLimit"] != (128 if static else 64)
            ):
                raise RunnerError("Runner container controls were not applied")
        finally:
            self.remove(identity)
