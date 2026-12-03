"""Inspect only mount metadata; never read provider files or container environments."""

import json
import subprocess
import sys

# Explicit container IDs from the caller's Compose project; never discover unrelated services.
web, worker, publisher, connector = sys.argv[1:]
values = {}
for kind, identity in zip(
    ("web", "worker", "publisher", "connector"), (web, worker, publisher, connector), strict=True
):
    mounts = json.loads(
        subprocess.check_output(["docker", "inspect", "--format", "{{json .Mounts}}", identity])
    )
    values[kind] = {m["Destination"]: m["Source"] for m in mounts}
assert "/var/lib/devloop-github" in values["publisher"]
assert "/var/lib/devloop-connections" in values["connector"]
github = values["publisher"]["/var/lib/devloop-github"]
codex = values["connector"]["/var/lib/devloop-connections"]
assert github != codex
for kind, mounts in values.items():
    assert github not in mounts.values() or kind == "publisher"
    assert codex not in mounts.values() or kind == "connector"
    assert not any(p == "/var/run/docker.sock" or p.startswith("/home/") for p in mounts)
print("PASS separate GitHub publisher and Codex/SSH connector credential mounts")
