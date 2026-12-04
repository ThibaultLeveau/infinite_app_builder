"""Transactional workspace persistence and atomic retry receipts."""

import hashlib
import json
from datetime import datetime

from sqlalchemy import inspect, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from devloop.storage.models import (
    Chat,
    Folder,
    Integration,
    LoopSettings,
    Message,
    Mutation,
    Project,
    now,
)


class WorkspaceError(Exception):
    def __init__(self, code: str, message: str):
        self.code = code
        self.message = message
        super().__init__(message)


def record(row) -> dict:
    values = {column.key: getattr(row, column.key) for column in inspect(type(row)).columns}
    values.pop("name_key", None)
    return {
        key: value.isoformat() if isinstance(value, datetime) else value
        for key, value in values.items()
    }


def require(session: Session, model, identity, *, lock=False):
    row = session.get(model, identity, with_for_update=lock)
    if row is None:
        raise WorkspaceError("not_found", "This item no longer exists.")
    return row


def check_version(row, version: int):
    if (row.version if row else 0) != version:
        raise WorkspaceError("conflict", "This item changed in another tab. Reload before saving.")


def check_folder(session, project_id, folder_id):
    if folder_id and require(session, Folder, folder_id).project_id != project_id:
        raise WorkspaceError("invalid_folder", "Choose a folder from this project.")


class WorkspaceRepository:
    def __init__(self, engine):
        self.engine = engine

    def mutate(self, key: str, operation: str, payload: dict, action) -> dict:
        fingerprint = hashlib.sha256(
            json.dumps([operation, payload], sort_keys=True).encode()
        ).hexdigest()
        try:
            with Session(self.engine) as session, session.begin():
                claimed = session.execute(
                    insert(Mutation)
                    .values(key=key, fingerprint=fingerprint)
                    .on_conflict_do_nothing(index_elements=[Mutation.key])
                    .returning(Mutation.key)
                ).scalar_one_or_none()
                if claimed is None:
                    previous = require(session, Mutation, key)
                    if previous.fingerprint != fingerprint:
                        raise WorkspaceError(
                            "idempotency_conflict",
                            "This request key was already used for a different action.",
                        )
                    return previous.result
                result = action(session)
                require(session, Mutation, key).result = result
                return result
        except IntegrityError:
            raise WorkspaceError(
                "conflict",
                "That name is already in use, or this item changed. Reload and try again.",
            ) from None

    def projects(self) -> list[dict]:
        with Session(self.engine) as session:
            return [
                record(row)
                for row in session.scalars(select(Project).order_by(Project.name_key, Project.id))
            ]

    def project(self, identity: str) -> dict:
        with Session(self.engine) as session:
            return record(require(session, Project, identity))

    def save_project(self, data: dict, key: str, identity: str | None = None) -> dict:
        def action(session):
            values = {
                k: v
                for k, v in data.items()
                if k not in ("version", "github_job_id", "ssh_job_id", "directory")
            }
            if not identity:
                from devloop.storage.sources import project_source

                values["source"] = project_source(session, data)
            values["name_key"] = data["name"].casefold()
            if identity:
                row = require(session, Project, identity, lock=True)
                check_version(row, data["version"])
                if row.source and values["repository"] != row.repository:
                    raise WorkspaceError(
                        "invalid_source", "The verified repository cannot be changed here."
                    )
                for name, value in values.items():
                    setattr(row, name, value)
                row.version += 1
                row.updated_at = now()
            else:
                row = Project(**values)
                session.add(row)
            session.flush()
            return record(row)

        return self.mutate(key, f"project:{identity or 'new'}", data, action)

    def folders(self, project_id: str) -> list[dict]:
        with Session(self.engine) as session:
            require(session, Project, project_id)
            return [
                record(row)
                for row in session.scalars(
                    select(Folder).where(Folder.project_id == project_id).order_by(Folder.name_key)
                )
            ]

    def create_folder(self, project_id: str, data: dict, key: str) -> dict:
        def action(session):
            require(session, Project, project_id, lock=True)
            row = Folder(project_id=project_id, name=data["name"], name_key=data["name"].casefold())
            session.add(row)
            session.flush()
            return record(row)

        return self.mutate(key, f"folder:{project_id}", data, action)

    def chats(self, project_id: str, folder_id: str | None = None) -> list[dict]:
        with Session(self.engine) as session:
            require(session, Project, project_id)
            check_folder(session, project_id, folder_id)
            query = select(Chat).where(Chat.project_id == project_id)
            if folder_id:
                query = query.where(Chat.folder_id == folder_id)
            return [
                record(row)
                for row in session.scalars(query.order_by(Chat.updated_at.desc(), Chat.id))
            ]

    def chat(self, identity: str) -> dict:
        with Session(self.engine) as session:
            return record(require(session, Chat, identity))

    def create_chat(self, project_id: str, data: dict, key: str) -> dict:
        def action(session):
            from devloop.storage.decisions import save_decision
            from devloop.storage.runs import lock_capacity

            lock_capacity(session)
            require(session, Project, project_id, lock=True)
            check_folder(session, project_id, data["folder_id"])
            row = Chat(project_id=project_id, folder_id=data["folder_id"], title=data["title"])
            session.add(row)
            session.flush()
            message = Message(chat_id=row.id, body=data["message"])
            session.add(message)
            session.flush()
            if data.get("is_decision", True):
                save_decision(session, project_id, message.body, message_id=message.id)
            return record(row)

        payload = {k: v for k, v in data.items() if not (k == "is_decision" and v is True)}
        return self.mutate(key, f"chat:{project_id}", payload, action)

    def update_chat(self, identity: str, data: dict, key: str) -> dict:
        def action(session):
            row = require(session, Chat, identity, lock=True)
            check_version(row, data["version"])
            check_folder(session, row.project_id, data["folder_id"])
            row.title, row.folder_id = data["title"], data["folder_id"]
            row.version += 1
            row.updated_at = now()
            session.flush()
            return record(row)

        return self.mutate(key, f"chat-update:{identity}", data, action)

    def messages(self, chat_id: str) -> list[dict]:
        from devloop.storage.models import ProjectDecision

        with Session(self.engine) as session:
            require(session, Chat, chat_id)
            rows = session.execute(
                select(Message, ProjectDecision.id)
                .outerjoin(ProjectDecision, ProjectDecision.message_id == Message.id)
                .where(Message.chat_id == chat_id)
                .order_by(Message.created_at, Message.id)
            )
            return [
                {**record(row), "is_decision": decision_id is not None} for row, decision_id in rows
            ]

    def create_message(self, chat_id: str, data: dict, key: str) -> dict:
        def action(session):
            from devloop.storage.decisions import save_decision
            from devloop.storage.runs import lock_capacity

            lock_capacity(session)
            chat = require(session, Chat, chat_id, lock=True)
            chat.updated_at = now()
            chat.version += 1
            row = Message(chat_id=chat_id, body=data["body"])
            session.add(row)
            session.flush()
            if data.get("is_decision", True):
                require(session, Project, chat.project_id, lock=True)
                save_decision(session, chat.project_id, row.body, message_id=row.id)
            return {**record(row), "is_decision": data.get("is_decision", True)}

        payload = {k: v for k, v in data.items() if not (k == "is_decision" and v is True)}
        return self.mutate(key, f"message:{chat_id}", payload, action)

    def decisions(self, project_id: str) -> dict:
        from devloop.storage.decisions import decision_context

        with Session(self.engine) as session:
            require(session, Project, project_id)
            return {"project_id": project_id, **decision_context(session, project_id)}

    def save_decisions(self, project_id: str, data: dict, key: str) -> dict:
        from devloop.storage.decisions import decision_context, save_decision
        from devloop.storage.runs import lock_capacity

        def action(session):
            lock_capacity(session)
            require(session, Project, project_id, lock=True)
            save_decision(session, project_id, data["document"], version=data["version"])
            return {"project_id": project_id, **decision_context(session, project_id)}

        return self.mutate(key, f"decisions:{project_id}", data, action)

    def loop(self, project_id: str) -> dict | None:
        with Session(self.engine) as session:
            require(session, Project, project_id)
            row = session.get(LoopSettings, project_id)
            return record(row) if row else None

    def save_loop(self, project_id: str, data: dict, key: str) -> dict:
        def action(session):
            require(session, Project, project_id, lock=True)
            row = session.get(LoopSettings, project_id)
            check_version(row, data["version"])
            if row is None:
                row = LoopSettings(project_id=project_id)
                session.add(row)
            for name, value in data.items():
                setattr(row, name, value)
            row.version = data["version"] + 1
            session.flush()
            return record(row)

        # Keep identical pre-template requests replayable after the additive migration.
        # Persist the complete replacement, but canonicalize the new default fields
        # to their historical absence when computing the retry fingerprint.
        defaults = {"template_id": "custom", "template_version": 1, "objective": ""}
        payload = data
        if all(data.get(name, default) == default for name, default in defaults.items()):
            payload = {name: value for name, value in data.items() if name not in defaults}
        return self.mutate(key, f"loop:{project_id}", payload, action)

    def integrations(self) -> list[dict]:
        with Session(self.engine) as session:
            return [
                record(row)
                for row in session.scalars(select(Integration).order_by(Integration.kind))
            ]

    def save_integration(self, data: dict, key: str) -> dict:
        def action(session):
            row = session.get(Integration, data["kind"], with_for_update=True)
            check_version(row, data["version"])
            if row is None:
                row = Integration(kind=data["kind"])
                session.add(row)
            row.config = data["config"]
            row.version = data["version"] + 1
            session.flush()
            return record(row)

        return self.mutate(key, f"integration:{data['kind']}", data, action)
