"""Install the trusted broker and migration metadata independently of the working checkout."""

import argparse
import os
import shutil
import subprocess
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("destination", type=Path)
args = parser.parse_args()
root = Path(__file__).resolve().parent.parent
destination = args.destination.resolve()
destination.mkdir(parents=True, mode=0o700, exist_ok=True)
subprocess.run(
    ["uv", "sync", "--project", str(root), "--locked", "--no-dev", "--no-editable"],
    env={**os.environ, "UV_PROJECT_ENVIRONMENT": str(destination / ".venv")},
    check=True,
)
shutil.copy2(root / "alembic.ini", destination / "alembic.ini")
shutil.copytree(
    root / "migrations",
    destination / "migrations",
    ignore=shutil.ignore_patterns("__pycache__"),
    dirs_exist_ok=True,
)
subprocess.run(
    [
        str(destination / ".venv/bin/python"),
        "-I",
        "-c",
        "import devloop, sys; from pathlib import Path; "
        "assert Path(devloop.__file__).is_relative_to(Path(sys.prefix)); "
        "from devloop.storage.database import expected_heads; "
        "assert len(expected_heads()) == 1; "
        "print('PASS packaged runner and pinned migration metadata')",
    ],
    cwd=destination,
    check=True,
)
