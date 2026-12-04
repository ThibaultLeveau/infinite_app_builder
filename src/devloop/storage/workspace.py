"""Transactional workspace persistence and atomic retry receipts."""

import hashlib
import json
from datetime import datetime

from sqlalchemy import inspect
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from devloop.storage.models import Mutation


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
