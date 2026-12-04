"""Small user-facing release records projected from verified cycle evidence."""

import re
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from devloop.agents.development import ReleaseNote


class ChangelogEntry(BaseModel):
    cycle_id: UUID
    number: int
    released_at: datetime
    category: Literal["feature", "improvement", "fix", "maintenance", "update"]
    title: str
    summary: str
    how_to_try: str
    notes_source: Literal["reviewed", "legacy"]
    revision: str
    pull_request_url: str | None
    application_url: str | None


class ProjectChangelog(BaseModel):
    entries: list[ChangelogEntry]
    next_before: int | None


def release_entry(row):
    """The storage query supplies only completed, mutually matching release evidence."""
    from devloop.workflow.development_contracts import DevelopmentConfig

    try:
        note = ReleaseNote.model_validate(row["release_note"])
    except ValueError:
        note = None
    title = row["title"]
    repository, number = row["repository"], row["pr_number"]
    pr_url = (
        f"https://github.com/{repository}/pull/{number}"
        if isinstance(repository, str)
        and re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository)
        and isinstance(number, int)
        and not isinstance(number, bool)
        and number > 0
        else None
    )
    try:
        app_url = DevelopmentConfig.target_url(row["public_url"] or "") or None
    except (ValueError, TypeError, AttributeError):
        app_url = None
    return ChangelogEntry(
        cycle_id=row["id"],
        number=row["number"],
        released_at=row["finished_at"],
        category=note.category if note else "update",
        title=note.title
        if note
        else (title[:160] if isinstance(title, str) and title else "Application update"),
        summary=note.summary
        if note
        else (
            "This earlier update was deployed and verified before detailed release notes "
            "were available."
        ),
        how_to_try=note.how_to_try if note else "",
        notes_source="reviewed" if note else "legacy",
        revision=row["revision"],
        pull_request_url=pr_url,
        application_url=app_url,
    ).model_dump(mode="json")
