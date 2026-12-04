"""Trusted file bridge, invoked only inside the disposable container."""

import base64
import json
import os
import shutil
import stat
import sys

sys.path.insert(0, "/opt")

from pathlib import Path

from source_contract import source_files

ROOT = Path("/work")


def snapshot():
    files = {}
    for directory, dirs, names in os.walk(ROOT, followlinks=False):
        dirs[:] = [d for d in dirs if d not in ("node_modules", ".git", "__pycache__")]
        for name in dirs + names:
            if (Path(directory) / name).is_symlink():
                raise ValueError("Symlinks cannot enter a release")
        for name in names:
            path = Path(directory) / name
            if not stat.S_ISREG(path.stat().st_mode):
                raise ValueError("Only regular files can enter a release")
            if path.stat().st_size > 4_000_000:
                raise ValueError("File exceeds the artifact bound")
            files[str(path.relative_to(ROOT))] = path.read_text(encoding="utf-8")
    return source_files(files)


def main():
    data = json.loads(sys.stdin.buffer.read(40_000_001))
    if data["action"] == "restore":
        files = source_files(data["files"])
        for item in ROOT.iterdir():
            if item.is_dir() and not item.is_symlink():
                shutil.rmtree(item)
            else:
                item.unlink()
        for name, content in files.items():
            path = ROOT / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        return {"success": True}
    if data["action"] == "export":
        return {"success": True, "files": snapshot()}
    if data["action"] == "image":
        path = Path(data["path"])
        if (
            not path.is_absolute()
            or path.resolve() != path
            or not any(path.is_relative_to(p) for p in (ROOT, Path("/tmp")))
        ):
            raise ValueError("Choose an image in /work or /tmp without symlinks")
        if not path.is_file() or path.stat().st_size > 4_000_000:
            raise ValueError("Choose an image below 4 MB")
        raw = path.read_bytes()
        kind = (
            "png"
            if raw.startswith(b"\x89PNG\r\n\x1a\n")
            else "jpeg"
            if raw.startswith(b"\xff\xd8\xff")
            else None
        )
        if not kind:
            raise ValueError("Choose a PNG or JPEG screenshot")
        return {
            "success": True,
            "image": "data:image/" + kind + ";base64," + base64.b64encode(raw).decode(),
        }
    raise ValueError("Unsupported file operation")


if __name__ == "__main__":
    try:
        print(json.dumps(main(), ensure_ascii=False))
    except (OSError, ValueError, UnicodeError) as error:
        print(json.dumps({"success": False, "text": str(error)[:1000]}))
        sys.exit(1)
