"""Database and migration readiness reads."""

from sqlalchemy import text


def ping_database(engine):
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))


def migration_revision(engine):
    with engine.connect() as connection:
        return connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
