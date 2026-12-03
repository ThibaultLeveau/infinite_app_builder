"""Trusted static verifier, copied into the read-only isolated runner image."""

import hashlib
import json
import re
import subprocess
from pathlib import Path


def digest(files):
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()


def command(args, name, timeout=30):
    try:
        result = subprocess.run(args, cwd="/work", capture_output=True, text=True, timeout=timeout)
        return {
            "name": name,
            "exit_code": result.returncode,
            "output": (result.stdout + result.stderr)[-6000:],
        }
    except subprocess.TimeoutExpired:
        return {"name": name, "exit_code": 124, "output": "Check exceeded its time limit."}


def verify(job):
    files = job["files"]
    if (
        len(files) > 150
        or sum(len(v.encode()) for v in files.values()) > 1_000_000
        or digest(files) != job["source_digest"]
    ):
        raise ValueError("Invalid candidate input")
    for name, content in files.items():
        if (
            not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_./-]*", name)
            or any(p in ("", ".", "..") or p.startswith(".") for p in name.split("/"))
            or len(content.encode()) > 65536
        ):
            raise ValueError("Invalid static file")
        path = Path("/work") / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    checks = []
    for name in sorted(files):
        if name.endswith((".mjs", ".js")):
            checks.append(command(["node", "--check", name], "Syntax: " + name, timeout=5))
    tests = sorted(name for name in files if name.endswith(".test.mjs"))
    if not tests:
        raise ValueError("Behavioral tests are required")
    test = command(["node", "--test", "--test-reporter=tap", *tests], "Node behavioral tests")
    checks.append(test)
    passed = re.findall(r"^# pass (\d+)$", test["output"], re.MULTILINE)
    count = int(passed[-1]) if passed and test["exit_code"] == 0 else 0
    browser = command(["node", "/opt/static_browser.cjs"], "Browser and keyboard journeys", 45)
    # Browser evidence is structured separately, never executed by the host.
    screenshots = []
    if browser["exit_code"] == 0:
        try:
            evidence = json.loads(browser["output"])
            screenshots = evidence["screenshots"]
            browser["output"] = evidence["summary"]
        except (ValueError, KeyError):
            browser["exit_code"] = 1
    checks.append(browser)
    unchanged = all(
        (Path("/work") / p).is_file()
        and not (Path("/work") / p).is_symlink()
        and (Path("/work") / p).read_text(encoding="utf-8") == v
        for p, v in files.items()
    )
    unchanged = unchanged and {
        str(p.relative_to("/work")) for p in Path("/work").rglob("*") if p.is_file()
    } == set(files)
    checks.append(
        {
            "name": "Candidate files unchanged by tests",
            "exit_code": 0 if unchanged else 1,
            "output": "Compared all candidate files.",
        }
    )
    return {
        "source_digest": job["source_digest"],
        "tests_passed": count,
        "browser_passed": browser["exit_code"] == 0,
        "passed": count > 0 and all(c["exit_code"] == 0 for c in checks),
        "checks": checks,
        "screenshots": screenshots,
    }
