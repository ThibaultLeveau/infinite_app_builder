"""Resolve the local Compose database without printing credentials, then run the broker."""

import os
import subprocess
import sys

from dotenv import dotenv_values
from sqlalchemy.engine import URL

config = dotenv_values(".env")
port = (
    subprocess.check_output(["docker", "compose", "port", "db", "5432"], text=True)
    .strip()
    .rsplit(":", 1)[1]
)
password = os.environ.get(
    "DEVLOOP_POSTGRES_PASSWORD", config.get("DEVLOOP_POSTGRES_PASSWORD") or "devloop-local-only"
)
url = URL.create(
    "postgresql+psycopg",
    username="devloop",
    password=password,
    host="127.0.0.1",
    port=int(port),
    database="devloop",
)
environment = {
    "PATH": os.environ["PATH"],
    "DEVLOOP_DATABASE_URL": url.render_as_string(hide_password=False),
    "DEVLOOP_RUNNER_IMAGE": "local/devloop-runner:development",
    "PYTHONUNBUFFERED": "1",
}
os.execve(sys.executable, [sys.executable, "-m", "devloop.runner"], environment)
