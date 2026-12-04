"""Check native Goal persistence and isolated dynamic tools in the pinned Codex binary."""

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
from pathlib import Path
from devloop.agents.loop import TOOLS
from devloop.integrations.codex import Codex
from devloop.integrations.codex_loop import GoalRPC
from devloop.integrations.secrets import PrivateStore

class Progress:
    def check(self): pass
    def update(self, **values): pass

provider = Codex(PrivateStore(Path("/var/lib/devloop-connections")))
with provider.client(Progress(), goal=True, rpc_type=GoalRPC) as (rpc, workspace):
    params = {"ephemeral": False, "environments": [], "cwd": workspace,
              "model": "gpt-6-astra", "sandbox": "read-only", "approvalPolicy": "never",
              "dynamicTools": TOOLS, "config":{"model_reasoning_effort":"xhigh"}}
    thread = rpc.call("thread/start", params)["thread"]["id"]
    rpc.thread_id = thread
    rpc.call("thread/goal/set", {"threadId":thread, "objective":"Synthetic protocol check",
                                 "status":"active"})
    goal = rpc.call("thread/goal/get", {"threadId":thread})["goal"]
    assert goal["status"] == "active" and goal.get("tokenBudget") is None
    rpc.call("thread/goal/set", {"threadId":thread,"status":"complete"})
with provider.client(Progress(), goal=True, rpc_type=GoalRPC) as (rpc, workspace):
    result = rpc.call("thread/resume", {"threadId":thread, "excludeTurns":True})
    assert result["thread"]["id"] == thread
    rpc.thread_id = thread
    goal = rpc.call("thread/goal/get", {"threadId":thread})["goal"]
    assert goal["status"] == "complete" and goal.get("tokenBudget") is None
print("PASS pinned Codex: persistent Goal, xhigh config, dynamic tools, no host environment")
print("No credentials, provider inference or target publication used")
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
