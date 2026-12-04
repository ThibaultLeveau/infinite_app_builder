"""Bounded release history without fetching candidate sources or credentials."""

from sqlalchemy import select

from devloop.storage.development_models import DevelopmentCycle as Cycle
from devloop.workflow.changelog import release_entry


def project_changelog(session, project_id, *, limit=20, before=None):
    if not 1 <= limit <= 50 or (before is not None and before < 1):
        raise ValueError("Use 1–50 entries and a positive cycle cursor")
    context = Cycle.context
    revision = context["deploy"]["revision"].as_string()
    candidate = context["candidate_digest"].as_string()
    query = select(
        Cycle.id,
        Cycle.number,
        Cycle.finished_at,
        context["analyse"]["title"].as_string().label("title"),
        context["review"]["release_note"].label("release_note"),
        context["publish"]["number"].label("pr_number"),
        revision.label("revision"),
        Cycle.config["public_url"].as_string().label("public_url"),
        Cycle.config["repository"].as_string().label("repository"),
    ).where(
        Cycle.project_id == project_id,
        Cycle.state == "succeeded",
        Cycle.stage == "deploy",
        Cycle.finished_at.is_not(None),
        context["deploy"]["ready"].as_boolean().is_(True),
        context["merge"]["merged"].as_boolean().is_(True),
        context["merge"]["checks_passed"].as_boolean().is_(True),
        context["review"]["passed"].as_boolean().is_(True),
        context["verify"]["passed"].as_boolean().is_(True),
        revision.op("~")("^[a-f0-9]{40}$"),
        revision == context["merge"]["merge_sha"].as_string(),
        candidate.op("~")("^[a-f0-9]{64}$"),
        candidate == context["deploy"]["source_digest"].as_string(),
        candidate == context["verify"]["source_digest"].as_string(),
        candidate == context["publish"]["source_digest"].as_string(),
        context["merge"]["head_sha"].as_string() == context["publish"]["head_sha"].as_string(),
    )
    if before is not None:
        query = query.where(Cycle.number < before)
    rows = session.execute(query.order_by(Cycle.number.desc()).limit(limit + 1)).mappings().all()
    return {
        "entries": [release_entry(row) for row in rows[:limit]],
        "next_before": rows[limit - 1]["number"] if len(rows) > limit else None,
    }
