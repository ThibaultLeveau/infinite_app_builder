"""Fixed release verification inside a fresh isolated container."""

import json
import subprocess
import sys

sys.path.insert(0, "/opt")

from pathlib import Path

from sandbox_io import snapshot
from source_contract import digest


def main():
    files = snapshot()
    tests = sorted(
        str(p)
        for p in Path("/work").rglob("*")
        if p.is_file() and p.name.endswith((".test.mjs", ".test.cjs", ".test.js"))
    )
    reports, passed = [], True
    if tests:
        result = subprocess.run(["node", "--test", *tests], capture_output=True, text=True)
        passed = result.returncode == 0
        reports.append("Node tests:\n" + (result.stdout + result.stderr)[-24000:])
    result = subprocess.run(["node", "/opt/static_browser.cjs"], capture_output=True, text=True)
    passed = passed and result.returncode == 0
    reports.append(
        "Browser:\n"
        + (
            result.stderr
            if result.returncode
            else "320, 768 and 1440px: loads, controls, no errors or overflow."
        )
    )
    if snapshot() != files:
        passed = False
        reports.append("Checks modified the candidate. Keep test output in /tmp.")
    return {
        "passed": passed,
        "source_digest": digest(files),
        "tests_passed": len(tests) if passed else 0,
        "summary": "\n\n".join(reports),
        "test_files": len(tests),
    }


if __name__ == "__main__":
    try:
        print(json.dumps(main()))
    except Exception as error:
        print(
            json.dumps(
                {"passed": False, "source_digest": digest(snapshot()), "summary": str(error)[:4000]}
            )
        )
        sys.exit(1)
