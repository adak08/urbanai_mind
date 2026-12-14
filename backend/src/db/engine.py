"""Engine factories for the API, workers and migrations."""

from sqlalchemy import create_engine, pool


def create_api_engine(database_url):
    return create_engine(
        database_url, pool_size=5, max_overflow=5, pool_timeout=4,
        pool_pre_ping=True, hide_parameters=True, connect_args={"timeout": 5},
    )


def create_worker_engine(database_url):
    return create_engine(database_url, hide_parameters=True, connect_args={"timeout": 3})


def create_migration_engine(database_url):
    return create_engine(database_url, poolclass=pool.NullPool)
