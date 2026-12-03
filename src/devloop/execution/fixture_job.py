"""Credential-free fixture job. Execute ONLY inside the dedicated runner image."""

import json
import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path


def command(args, *, check=False):
    result = subprocess.run(args, cwd="/work", capture_output=True, text=True, timeout=15)
    if check and result.returncode:
        raise RuntimeError("Fixture preparation failed")
    return result


def git(*args):
    return command(["git", "-c", "core.hooksPath=/dev/null", *args], check=True).stdout.strip()


def check(name, *tests):
    result = command([sys.executable, "-m", "unittest", "-v", *tests])
    return {
        "name": name,
        "exit_code": result.returncode,
        "output": (result.stdout + result.stderr)[-10000:],
    }


def probe():
    assert os.getuid() == 10001
    assert not Path("/home/deploy").exists()
    assert not Path("/var/run/docker.sock").exists()
    assert not Path("/run/user/1000/docker.sock").exists()
    assert not any(
        key.startswith(("DEVLOOP_", "GITHUB_", "OPENAI_", "CODEX_")) for key in os.environ
    )
    with socket.socket() as connection:
        connection.settimeout(1)
        assert connection.connect_ex(("127.0.0.1", 5432)) != 0
    try:
        Path("/opt/write-probe").write_text("must fail")
    except OSError:
        pass
    else:
        raise AssertionError("Root filesystem is writable")
    return {"isolated": True}


def run(job):
    if job["role"] == "probe":
        return probe()
    if job["role"] == "static":
        from static_job import verify

        probe()
        return verify(job)
    if os.getuid() != 10001 or not Path("/opt/devloop-fixture-marker").exists():
        raise RuntimeError("Fixture jobs require the dedicated isolated runner image")
    for source in Path("/opt/fixture").iterdir():
        if source.is_file():
            shutil.copyfile(source, Path("/work") / source.name)
    os.environ.update(
        GIT_AUTHOR_NAME="DevLoop fixture",
        GIT_AUTHOR_EMAIL="fixture@example.invalid",
        GIT_COMMITTER_NAME="DevLoop fixture",
        GIT_COMMITTER_EMAIL="fixture@example.invalid",
        GIT_AUTHOR_DATE="2026-12-02T00:00:00Z",
        GIT_COMMITTER_DATE="2026-12-02T00:00:00Z",
    )
    git("init", "-b", "main")
    git("add", ".")
    git("commit", "-m", "Fixture baseline")
    base = git("rev-parse", "HEAD")
    branch_name = f"devloop/{job['run_id']}/fixture"
    git("checkout", "-b", branch_name)
    files = job["files"]
    if not set(files) <= {"store.py", "summary.py"}:
        raise ValueError("Unknown fixture artifact")
    for name, content in files.items():
        (Path("/work") / name).write_text(content)
    role, task = job["role"], job["task_key"]
    result = dict(
        protocol=1,
        ok=True,
        summary="Fixture stage completed.",
        files=files,
        checks=[],
        baseline_checks=job["baseline_checks"],
        agent=None,
        diff="",
        commit_sha=base,
    )
    if role == "planner":
        tasks = []
        for key, title, criterion in [
            ("completion", "Persist task completion", "Completion survives reloading the store."),
            ("summary", "Count completed tasks", "The summary counts only completed tasks."),
        ]:
            tasks.append(
                dict(
                    key=key,
                    title=title,
                    scope=criterion,
                    acceptance_criteria=[criterion],
                    verification_plan=f"Run the {key} regression in the fixture.",
                    depends_on=[],
                )
            )
        result.update(
            summary="Two independent fixture changes planned.",
            agent=dict(summary="Persist completion and report the completed count.", tasks=tasks),
        )
    elif role == "developer":
        test = "test_tasks.Completion" if task == "completion" else "test_tasks.Summary"
        result["baseline_checks"] = [check("Baseline regression (expected failure)", test)]
        name = "store.py" if task == "completion" else "summary.py"
        source = (Path("/work") / name).read_text()
        if task == "completion":
            incomplete = job["scenario"] == "failure" or (
                job["scenario"] == "revision" and job["iteration"] == 1
            )
            if incomplete:
                source += (
                    "\n        # Fixture fault injection: persistence intentionally omitted.\n"
                )
            else:
                source += "\n        self.path.write_text(json.dumps(self.tasks))\n"
        else:
            source = source.replace(
                "return 0", 'return sum(1 for task in tasks if task["completed"])'
            )
        (Path("/work") / name).write_text(source)
        files = {name: source}
        result.update(
            files=files,
            summary=f"Prepared {task} change · iteration {job['iteration']}.",
            agent=dict(
                summary=f"Updated {name} in the fixture branch.",
                changed_files=[name],
                handoff="Run the independent regression check. This adapter is deterministic.",
            ),
        )
    elif role in ("verify", "integrate", "user", "reviewer"):
        tests = (
            ["test_tasks.Completion" if task == "completion" else "test_tasks.Summary"]
            if role in ("verify", "reviewer")
            else ["test_tasks"]
        )
        result["checks"] = [
            check(
                "User journey: add, complete, reload and count"
                if role == "user"
                else "python -m unittest -v " + " ".join(tests),
                *tests,
            )
        ]
        result["ok"] = all(c["exit_code"] == 0 for c in result["checks"])
        result["summary"] = (
            "All fixture checks passed."
            if result["ok"]
            else "The fixture regression failed. Completion was not preserved after reload."
        )
        if role == "reviewer":
            result["agent"] = dict(
                summary="Reran regression checks for the fixture change.",
                outcome="approved" if result["ok"] else "changes_requested",
                findings=[]
                if result["ok"]
                else [
                    dict(
                        title="Completion is lost",
                        severity="blocking",
                        evidence="The reload regression failed.",
                        requested_change="Persist the completed task before returning.",
                    )
                ],
            )
        if role == "user":
            result["agent"] = dict(
                summary="Exercised the fixture's add, complete, reload and count journey.",
                journeys=[
                    dict(
                        name="Complete a task and reload",
                        outcome="passed" if result["ok"] else "failed",
                        expected="The completed state and count survive reload.",
                        observed="The journey assertions passed."
                        if result["ok"]
                        else "The journey assertions failed.",
                        evidence=result["checks"][0]["output"][:4000],
                    )
                ],
                findings=[],
            )
    else:
        raise ValueError("Unsupported fixture role")
    git("add", "store.py", "summary.py")
    if command(["git", "diff", "--cached", "--quiet"]).returncode == 1:
        git("commit", "-m", f"Fixture {role} iteration {job['iteration']}")
    result["diff"] = git("diff", base, "HEAD", "--", "store.py", "summary.py")[:32000]
    result["commit_sha"] = git("rev-parse", "HEAD")
    return result


if __name__ == "__main__":
    incoming = sys.stdin.buffer.read(1500001)
    if len(incoming) > 1500000:
        raise ValueError("Job input too large")
    print(json.dumps(run(json.loads(incoming))))
