"""Alembic environment. Migrations are written by hand (no autogenerate), so no model metadata is imported."""

from alembic import context
from sqlalchemy import create_engine

from app.core.config import settings, sqlalchemy_url


def run_migrations_online() -> None:
    # A caller (app startup, tests) may hand in a ready connection; otherwise connect from settings.
    connection = context.config.attributes.get("connection")
    if connection is not None:
        _run(connection)
        return
    engine = create_engine(sqlalchemy_url(settings.DATABASE_URL))
    with engine.begin() as conn:
        _run(conn)


def _run(connection) -> None:
    context.configure(connection=connection, target_metadata=None)
    with context.begin_transaction():
        context.run_migrations()


run_migrations_online()
