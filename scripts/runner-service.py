"""Prepare protected configuration for the approved host runner service; no secret output."""

import argparse
import os
from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy.engine import make_url

from devloop.settings import Settings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True)
    parser.add_argument("--revision", required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parent.parent
    source = root / ".env.production"
    if source.stat().st_mode & 0o077:
        raise SystemExit("Production environment must be protected with mode 600")
    settings = Settings(_env_file=source)
    config = dotenv_values(source)
    port = int(
        os.environ.get("DEVLOOP_RUNNER_DB_PORT", config.get("DEVLOOP_RUNNER_DB_PORT") or "55433")
    )
    if not 1024 <= port <= 65535:
        raise SystemExit("Invalid runner database port")
    url = make_url(settings.database_url.get_secret_value()).set(host="127.0.0.1", port=port)
    destination = root / ".deployment"
    destination.mkdir(mode=0o700, exist_ok=True)
    values = {
        "DEVLOOP_DATABASE_URL": url.render_as_string(hide_password=False),
        "DEVLOOP_RUNNER_IMAGE": args.image,
        "DEVLOOP_REVISION": args.revision,
        "DEVLOOP_RUNNER_SLOTS": "4",
        "DEVLOOP_JOB_TIMEOUT_SECONDS": "60",
    }
    environment = destination / "runner.env"
    descriptor = os.open(environment, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w") as stream:
        for key, value in values.items():
            if any(char in value for char in "\r\n\0"):
                raise SystemExit("Invalid service configuration")
            escaped = value.replace("\\", "\\\\").replace('"', '\\"')
            stream.write(f'{key}="{escaped}"\n')
    os.chmod(environment, 0o600)
    unit = f"""# Managed by DevLoop scripts/runner-service.py
[Unit]
Description=DevLoop isolated fixture runner broker
After=network.target

[Service]
Type=simple
WorkingDirectory={root}
EnvironmentFile={environment}
Environment=PATH=/usr/local/bin:/usr/bin:/bin
ExecStart={root}/.venv/bin/python -m devloop.runner
Restart=on-failure
RestartSec=5
TimeoutStopSec=45
NoNewPrivileges=true
RestrictSUIDSGID=true
UMask=0077

[Install]
WantedBy=default.target
"""
    (destination / "devloop-runner.service").write_text(unit)
    print("Prepared runner service and protected environment; no operator/provider secrets copied.")


if __name__ == "__main__":
    main()
