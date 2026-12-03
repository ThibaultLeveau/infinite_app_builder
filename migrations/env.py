"""Alembic uses the same validated database configuration as the application."""

from alembic import context

from devloop.settings import Settings
from devloop.storage import (  # noqa: F401 — register migration metadata
    connections_models,
    development_models,
    models,
    publishing_models,
    runs_models,
)
from devloop.storage.database import Base, make_engine


def run_migrations() -> None:
    settings = Settings()
    if context.is_offline_mode():
        context.configure(
            url=settings.database_url.get_secret_value(),
            target_metadata=Base.metadata,
            literal_binds=True,
        )
        with context.begin_transaction():
            context.run_migrations()
    else:
        engine = make_engine(settings)
        try:
            with engine.connect() as connection:
                context.configure(connection=connection, target_metadata=Base.metadata)
                with context.begin_transaction():
                    context.run_migrations()
        finally:
            engine.dispose()


run_migrations()
