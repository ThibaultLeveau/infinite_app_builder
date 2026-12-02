"""Provision the approved web access secrets without printing their values.

Run once after merge, before deploying the workspace release. The upstream public
snippet is installed/reloaded separately so the shared gateway can be validated.
"""

import argparse
import json
import os
import re
import secrets
import tempfile
from pathlib import Path

KEYS = ("DEVLOOP_OPERATOR_PROXY_SECRET", "DEVLOOP_CSRF_SECRET", "DEVLOOP_OPERATOR_API_TOKEN")


def atomic_private_write(path: Path, content: str):
    descriptor, temporary = tempfile.mkstemp(prefix=".devloop-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def provision(env_file: Path, proxy_dir: Path):
    if env_file.is_symlink() or env_file.stat().st_mode & 0o777 != 0o600:
        raise ValueError("The existing production environment file must be a regular mode-600 file")
    original = env_file.read_text()
    values = {}
    additions = []
    for key in KEYS:
        matches = [
            line.split("=", 1)[1] for line in original.splitlines() if line.startswith(key + "=")
        ]
        if len(matches) > 1:
            raise ValueError("Duplicate operator settings; resolve them before provisioning")
        value = matches[0] if matches else secrets.token_hex(32)
        if not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", value) or value.startswith("REPLACE_"):
            raise ValueError("Existing access secrets must be non-placeholder random values")
        values[key] = value
        if not matches:
            additions.append(f"{key}={value}\n")
    if len(set(values.values())) != len(KEYS):
        raise ValueError("Use distinct secrets for proxy, CSRF and API access")
    private_file = proxy_dir / "devloop-operator.caddy"
    snippet = "# Private operator assertion. Never commit or print this file.\n"
    snippet += "header_up X-DevLoop-Proxy " + json.dumps(values[KEYS[0]]) + "\n"
    if private_file.exists():
        if private_file.is_symlink() or private_file.stat().st_mode & 0o777 != 0o600:
            raise ValueError("The private proxy snippet must be a regular mode-600 file")
        if private_file.read_text() != snippet:
            raise ValueError("The existing assertion differs; coordinate rotation explicitly")
    if additions:
        atomic_private_write(env_file, original.rstrip("\n") + "\n" + "".join(additions))
    if not private_file.exists():
        atomic_private_write(private_file, snippet)
    print(
        "Operator access configured; secret values were not printed. "
        "Validate the proxy before reload."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, default=Path(".env.production"))
    parser.add_argument("--proxy-dir", type=Path, required=True)
    args = parser.parse_args()
    provision(args.env_file, args.proxy_dir)
