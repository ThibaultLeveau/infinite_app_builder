"""Initialize three pinned Codex processes with actual service limits, no credentials."""

import json
import subprocess
import sys
from uuid import uuid4

identity = sys.argv[1]
metadata = subprocess.check_output(
    [
        "docker",
        "inspect",
        "--format",
        "{{json .Image}} {{.HostConfig.Memory}} {{.HostConfig.PidsLimit}} {{.HostConfig.NanoCpus}}",
        identity,
    ],
    text=True,
).split()
image, memory, pids, cpus = metadata
name = "devloop-codex-capacity-" + uuid4().hex
script = r"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

from devloop.integrations.codex import Codex
from devloop.integrations.secrets import PrivateStore

class Progress:
    def check(self):
        pass

provider = Codex(PrivateStore(Path("/var/lib/devloop-connections")))
# A verified account has an initialized state database before development begins.
# Initialize only that empty local database; no sign-in or provider call is made.
with provider.client(Progress()):
    pass
ready = Barrier(3)
def initialize(_):
    with provider.client(Progress()) as (rpc, workspace):
        thread = rpc.call("thread/start", {
            "ephemeral": True, "cwd": workspace, "model": "gpt-6-astra",
            "sandbox": "read-only", "approvalPolicy": "never",
        })
        assert thread["thread"]["id"]
        ready.wait(timeout=30)
        assert rpc.process.poll() is None
        return True
with ThreadPoolExecutor(max_workers=3) as pool:
    assert all(pool.map(initialize, range(3)))
for metric in ("pids.peak", "memory.peak"):
    path = Path("/sys/fs/cgroup") / metric
    if path.exists():
        print(metric + "=" + path.read_text().strip())
print("PASS three real Codex app-servers and development threads; no credentials/network")
"""
try:
    subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--name",
            name,
            "-i",
            "--network",
            "none",
            "--read-only",
            "--memory",
            memory,
            "--pids-limit",
            pids,
            "--cpus",
            str(int(cpus) / 1_000_000_000),
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--tmpfs",
            "/tmp:size=64m,mode=1777",
            "--tmpfs",
            "/var/lib/devloop-connections:size=64m,mode=700,uid=10001,gid=10001",
            "--entrypoint",
            "python",
            json.loads(image),
            "-",
        ],
        input=script,
        text=True,
        check=True,
        timeout=90,
    )
finally:
    subprocess.run(["docker", "rm", "-f", name], capture_output=True, check=False)
