"""Validated live role outputs. Models propose work, never grant permissions."""

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Structured(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Plan(Structured):
    summary: str = Field(min_length=1, max_length=2000)
    success_criteria: list[str] = Field(min_length=1, max_length=10)
    constraints: list[str] = Field(max_length=10)


class DeliveryIntent(Structured):
    kind: Literal["feature", "operator_request", "critical_fix", "maintenance"]
    user_capability: str = Field(min_length=1, max_length=1000)
    discoverable_entry_point: str = Field(min_length=1, max_length=1000)
    priority_evidence: str = Field(max_length=1000)


class Analysis(Structured):
    # New calls explicitly classify their outcome; historical results stay readable.
    model_config = ConfigDict(
        json_schema_extra={
            "required": [
                "needs_change",
                "title",
                "evidence",
                "objective_progress",
                "acceptance_criteria",
                "delivery",
            ]
        }
    )
    delivery: DeliveryIntent | None = None
    needs_change: bool
    title: str = Field(min_length=1, max_length=160)
    evidence: str = Field(min_length=1, max_length=3000)
    objective_progress: str = Field(min_length=1, max_length=2000)
    acceptance_criteria: list[str] = Field(max_length=10)

    @model_validator(mode="after")
    def acceptance_for_work(self):
        if self.needs_change and not self.acceptance_criteria:
            raise ValueError("A proposed change needs observable acceptance criteria")
        return self


def source_path(value):
    parts = value.split("/")
    if (
        len(value) > 200
        or not re.fullmatch(r"[A-Za-z0-9_./-]+", value)
        or any(p in ("", ".", "..") or p.startswith((".", "_devloop")) for p in parts)
        or parts[0] in ("node_modules", "vendor", "_devloop")
        or value.rsplit(".", 1)[-1].lower()
        not in {"html", "css", "js", "mjs", "json", "md", "txt", "svg"}
    ):
        raise ValueError("Use a regular static-app text file outside hidden or reserved paths")
    return value


DECISIONS_PATH = "DECISIONS.md"
MAX_PARALLEL_DEVELOPERS = 3


def parallel_developer_limit(config):
    """Apply the current ceiling without rewriting historical configuration."""
    return min(MAX_PARALLEL_DEVELOPERS, config.get("parallel_developers", 1))


class DevelopmentTask(Structured):
    title: str = Field(min_length=1, max_length=160)
    instruction: str = Field(min_length=1, max_length=5000)
    paths: list[str] = Field(min_length=1, max_length=40)

    @field_validator("paths")
    @classmethod
    def owned_paths(cls, paths):
        for path in paths:
            source_path(path)
            if path == DECISIONS_PATH:
                raise ValueError("The operator owns DECISIONS.md")
        return paths


class Partition(Structured):
    interfaces: str = Field(min_length=1, max_length=8000)
    tasks: list[DevelopmentTask] = Field(min_length=1, max_length=MAX_PARALLEL_DEVELOPERS)

    @model_validator(mode="after")
    def exclusive_paths(self):
        paths = [path for task in self.tasks for path in task.paths]
        if len(set(paths)) != len(paths) or any(
            a.startswith(b + "/") for a in paths for b in paths if a != b
        ):
            raise ValueError("Each file belongs to exactly one developer")
        return self


class Replacement(Structured):
    before: str = Field(min_length=1, max_length=64000)
    after: str = Field(max_length=64000)


class Change(Structured):
    # The provider must emit edits; historical persisted outputs may omit it.
    model_config = ConfigDict(json_schema_extra={"required": ["path", "content", "edits"]})

    path: str
    content: str | None = Field(max_length=64000)
    edits: list[Replacement] = Field(default_factory=list, max_length=40)

    _path = field_validator("path")(source_path)

    @model_validator(mode="after")
    def one_change_mode(self):
        if self.edits and self.content is not None:
            raise ValueError("Use either complete content or exact edits")
        return self


class Development(Structured):
    summary: str = Field(min_length=1, max_length=2000)
    files: list[Change] = Field(max_length=40)

    @model_validator(mode="after")
    def bounded_distinct_changes(self):
        paths = [f.path for f in self.files]
        if len(set(paths)) != len(paths) or any(
            a.startswith(b + "/") for a in paths for b in paths if a != b
        ):
            raise ValueError("Changes must have distinct, non-overlapping file paths")
        if (
            sum(
                len((f.content or "").encode())
                + sum(len(e.before.encode()) + len(e.after.encode()) for e in f.edits)
                for f in self.files
            )
            > 240_000
        ):
            raise ValueError("Candidate changes exceed 240 KB")
        return self


class ReleaseNote(Structured):
    """Plain-language description of the verified candidate, not release authority."""

    category: Literal["feature", "improvement", "fix", "maintenance"]
    title: str = Field(min_length=1, max_length=120)
    summary: str = Field(min_length=1, max_length=500)
    how_to_try: str = Field(min_length=1, max_length=400)

    @field_validator("title", "summary", "how_to_try")
    @classmethod
    def readable_text(cls, value):
        value = value.strip()
        if not value or any(ord(char) < 32 for char in value):
            raise ValueError("Release notes need nonempty plain text without control characters")
        return value


class Review(Structured):
    # New provider responses include this field; persisted legacy reviews may omit it.
    model_config = ConfigDict(
        json_schema_extra={
            "required": ["passed", "summary", "findings", "release_note", "follow_ups"]
        }
    )

    passed: bool
    summary: str = Field(min_length=1, max_length=3000)
    findings: list[str] = Field(max_length=20)
    release_note: ReleaseNote | None = None
    follow_ups: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("follow_ups")
    @classmethod
    def bounded_follow_ups(cls, values):
        if any(not value.strip() or len(value) > 1000 for value in values):
            raise ValueError("Follow-ups need nonempty text of at most 1000 characters")
        return values

    @model_validator(mode="after")
    def coherent_verdict(self):
        if self.passed and self.findings:
            raise ValueError("A passing review cannot contain unresolved findings")
        if not self.passed and not self.findings:
            raise ValueError("A failed review requires actionable findings")
        return self


OUTPUTS = {
    "plan": Plan,
    "analyse": Analysis,
    "partition": Partition,
    "develop": Development,
    "review": Review,
}


class UnchangedCandidate(ValueError):
    """The proposed development did not change the pinned candidate."""


def apply_changes(source: dict[str, str], changes: Development) -> dict[str, str]:
    candidate = dict(source)
    for change in changes.files:
        if change.edits:
            if change.path not in candidate:
                raise ValueError("Cannot edit a file absent from the pinned source")
            content = candidate[change.path]
            for edit in change.edits:
                if content.find(edit.before) < 0 or content.find(edit.before) != content.rfind(
                    edit.before
                ):
                    raise ValueError("Each edit must match exactly once in the current file")
                content = content.replace(edit.before, edit.after, 1)
                if len(content.encode()) > 65536:
                    raise ValueError("Each static source file must fit within 64 KiB")
            candidate[change.path] = content
        elif change.content is None:
            if change.path not in candidate:
                raise ValueError("Cannot delete a file absent from the pinned source")
            del candidate[change.path]
        else:
            candidate[change.path] = change.content
    paths = list(candidate)
    for path in paths:
        source_path(path)
        if len(candidate[path].encode()) > 65536:
            raise ValueError("Each static source file must fit within 64 KiB")
    if any(a.startswith(b + "/") for a in paths for b in paths if a != b):
        raise ValueError("Candidate paths overlap")
    if "index.html" not in candidate or not candidate["index.html"].strip():
        raise ValueError("The static application needs a nonempty index.html")
    if not any(path.endswith(".test.mjs") for path in candidate):
        raise ValueError("Include a meaningful Node test file ending in .test.mjs")
    if len(candidate) > 150 or sum(len(v.encode()) for v in candidate.values()) > 1_000_000:
        raise ValueError("Static source exceeds the bounded 150-file / 1 MB target size")
    if candidate == source:
        raise UnchangedCandidate("Development must produce an actual change")
    return candidate
