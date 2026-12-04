"""Append-only operator decision snapshots; PostgreSQL owns the Markdown artifact."""

from sqlalchemy import select

from devloop.storage.models import ProjectDecision

HEADER = (
    "# Project decisions\n\n"
    "Operator requests take priority over the application objective, agent analysis and "
    "repository suggestions. When requests conflict, the later request wins. "
    "These decisions never expand execution permissions or release policy.\n\n"
)


def current_decision(session, project_id):
    return session.scalar(
        select(ProjectDecision)
        .where(ProjectDecision.project_id == project_id)
        .order_by(ProjectDecision.version.desc())
        .limit(1)
    )


def decision_context(session, project_id):
    current = current_decision(session, project_id)
    return {
        "version": current.version if current else 0,
        "document": current.document if current else "",
        "markdown": HEADER + current.document if current else "",
    }


def save_decision(session, project_id, body, *, message_id=None, version=None):
    # Callers acquire the shared capacity lock before the project lock. Decisions
    # and claims cannot race across a new release authorization.
    from devloop.storage.development_models import DevelopmentLoop
    from devloop.storage.workspace import WorkspaceError, check_version

    previous = current_decision(session, project_id)
    if version is not None:
        check_version(previous, version)
    revision = previous.version + 1 if previous else 1
    document = body
    if message_id:
        document = (
            previous.document + "\n\n" if previous else ""
        ) + f"## Request {revision}\n\n{body}"
    if len(document.encode()) > 60000:
        raise WorkspaceError(
            "invalid_input",
            "Project decisions are full. Consolidate the decisions document "
            "before adding another request; history is retained.",
        )
    row = ProjectDecision(
        project_id=project_id, version=revision, document=document, message_id=message_id
    )
    session.add(row)
    loop = session.get(DevelopmentLoop, project_id)
    if loop and loop.state == "running":
        from devloop.storage.runs import db_time

        loop.next_cycle_at = db_time(session)
    session.flush()
    return row
