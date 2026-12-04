"""Engine lifecycle and database/schema readiness, shared by web and worker."""

import logging

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine, func, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase

from devloop.settings import Settings

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    """Shared metadata; migrations own all schema changes."""


def make_engine(settings: Settings) -> Engine:
    return create_engine(
        settings.database_url.get_secret_value(),
        pool_pre_ping=True,
        connect_args={"connect_timeout": 3, "options": "-c statement_timeout=3000"},
    )


def expected_heads() -> set[str]:
    config = Config("alembic.ini")
    return set(ScriptDirectory.from_config(config).get_heads())


def database_ready(engine: Engine) -> bool:
    "Refuse readiness if PostgreSQL is down or migrations do not match this code."
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            revisions = set(
                connection.execute(text("SELECT version_num FROM alembic_version")).scalars()
            )
            return revisions == expected_heads()
    except SQLAlchemyError:
        # Connection errors may contain secrets; never include exception text in public logs.
        logger.warning("Database readiness failed; check connectivity and migrations")
        return False


def db_time(session):
    return session.scalar(func.clock_timestamp())
