"Deterministic release sequence. Models choose features, never publication policy."

import hashlib
import json
import re

STAGES = {
    "snapshot": "github",
    "plan": "codex",
    "develop": "codex",
    "verify": "runner",
    "issue": "github",
    "branch": "github",
    "publish": "github",
    "merge": "github",
    "deploy": "ssh",
}
NEXT = dict(zip(STAGES, list(STAGES)[1:], strict=False))


def digest(files):
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()


def sha(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{40}", value):
        raise ValueError("Invalid Git revision")
    return value


def source_path(value):
    if (
        not isinstance(value, str)
        or len(value) > 200
        or not re.fullmatch(r"[A-Za-z0-9_./-]+", value)
        or any(p in ("", ".", "..") or p.startswith((".", "_devloop")) for p in value.split("/"))
        or value.split("/")[0] in ("node_modules", "__pycache__")
        or value.rsplit(".", 1)[-1].lower()
        not in {
            "html",
            "css",
            "js",
            "mjs",
            "cjs",
            "json",
            "md",
            "txt",
            "svg",
            "glsl",
            "py",
            "sh",
            "toml",
            "yml",
            "yaml",
        }
    ):
        raise ValueError("Only regular static application files belong in a release")
    return value


def source_files(files):
    if not isinstance(files, dict) or len(files) > 2000:
        raise ValueError("Invalid source inventory")
    size = 0
    for path, content in files.items():
        source_path(path)
        if not isinstance(content, str) or len(content.encode()) > 4_000_000:
            raise ValueError("A source file exceeds the 4 MB artifact bound")
        size += len(content.encode())
    if size > 32_000_000:
        raise ValueError("Source exceeds the 32 MB artifact bound")
    return files


def phase(stage):
    return (
        "plan"
        if stage in ("snapshot", "plan")
        else "develop"
        if stage in ("develop", "verify")
        else "release"
    )


def advance(cycle, stage, output):
    "Accept only typed, matching evidence from the owner of the actual operation."
    context = dict(cycle.context)
    if stage == "snapshot":
        source_files(output["source"])
        sha(output["base_sha"])
        context.update(output)
        context["candidate"] = output["source"]
    elif stage == "plan":
        feature = output.get("feature", "").strip()
        if not feature or len(feature) > 4000:
            raise ValueError("Codex did not choose a usable next feature")
        cycle.feature = feature
        context["analyse"] = {"title": feature.splitlines()[0][:120], "evidence": feature}
    elif stage == "develop":
        if output.get("goal_status") != "complete":
            raise ValueError("The Codex goal is not complete")
        source_files(output["files"])
        context["candidate"] = output["files"]
        context["candidate_digest"] = digest(output["files"])
        context["develop"] = {"summary": output.get("summary", cycle.feature)}
        context.pop("verify", None)
    elif stage == "verify":
        if output.get("source_digest") != digest(context["candidate"]):
            raise ValueError("The verified files differ from the saved candidate")
        context["verify"] = output
        if output.get("passed") is not True:
            context["correction"] = output.get("summary", "Fix the failing checks.")
            cycle.goal_status = "active"
            cycle.context = context
            return "develop"
        context.pop("correction", None)
    elif stage == "merge" and output.get("pending") is True:
        return "merge"
    elif stage == "deploy":
        if (
            output.get("ready") is not True
            or output.get("https_verified") is not True
            or output.get("revision") != context["merge"]["merge_sha"]
            or output.get("source_digest") != context["candidate_digest"]
        ):
            raise ValueError("The public release does not match the verified revision")
        context[stage] = output
        cycle.context = context
        return None
    else:
        context[stage] = output
    cycle.context = context
    return NEXT[stage]
