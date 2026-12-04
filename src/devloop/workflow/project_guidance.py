"""Repository-owned architecture and scoped agent guidance for static projects."""

from pathlib import PurePosixPath

ARCHITECTURE_PATH = "docs/architecture.md"
AGENTS_PATH = "AGENTS.md"


def project_guidance(source, candidate=None):
    """Recognize existing plans without imposing new filenames on a project.

    Contents stay in the already bounded source context. Paths are pinned from the
    base so deleting a guide cannot silently replace the project's requirements.
    """
    current = source if candidate is None else candidate
    architecture = sorted(
        path
        for path in source
        if path.lower().endswith(".md")
        and any(
            "architecture" in part.lower().replace("_", "-").split("-")
            for part in PurePosixPath(path).with_suffix("").parts
        )
    )
    instructions = sorted(path for path in source if PurePosixPath(path).name == AGENTS_PATH)
    required = sorted(set((architecture or [ARCHITECTURE_PATH]) + instructions + [AGENTS_PATH]))
    return {
        "architecture_paths": architecture or [ARCHITECTURE_PATH],
        "agent_instructions": [
            {"path": path, "scope": str(PurePosixPath(path).parent)}
            for path in sorted(set(instructions + [AGENTS_PATH]))
        ],
        "required_paths": required,
        "initialization_paths": [path for path in required if not source.get(path, "").strip()],
        "missing_paths": [path for path in required if not current.get(path, "").strip()],
    }
