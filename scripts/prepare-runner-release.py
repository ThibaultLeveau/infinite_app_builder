"""Install the trusted broker and migration metadata independently of the working checkout."""

import argparse
import hashlib
import json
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
    [
        "uv",
        "sync",
        "--project",
        str(root),
        "--locked",
        "--no-dev",
        "--no-editable",
        "--reinstall-package",
        "devloop",
    ],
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
package_source = root / "src/devloop"
manifest = {
    path.relative_to(package_source).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
    for path in package_source.rglob("*")
    if path.is_file() and "__pycache__" not in path.parts
}
subprocess.run(
    [
        str(destination / ".venv/bin/python"),
        "-I",
        "-c",
        "import devloop, hashlib, json, sys; from pathlib import Path; "
        "package = Path(devloop.__file__).parent; "
        "assert package.is_relative_to(Path(sys.prefix)); "
        "assert all((package / name).is_file() and "
        "hashlib.sha256((package / name).read_bytes()).hexdigest() == digest "
        "for name, digest in json.loads(sys.argv[1]).items()), "
        "'Packaged files differ from source'; "
        "from devloop.storage.database import expected_heads; "
        "assert len(expected_heads()) == 1; "
        "print('PASS packaged runner source manifest and pinned migration metadata')",
        json.dumps(manifest),
    ],
    cwd=destination,
    check=True,
)
