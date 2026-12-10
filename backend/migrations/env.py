from __future__ import annotations

import app.models  # noqa: F401  (register tables)
from alembic import context
from app.core.config import get_settings
from app.database.base import Base
from sqlalchemy import create_engine, pool

target_metadata = Base.metadata


def sync_url() -> str:
    url = context.config.attributes.get("url") or get_settings().database_url
    return url.replace("+asyncpg", "+psycopg2").replace("postgresql+psycopg2", "postgresql+psycopg2").replace("+aiosqlite", "")


def run_migrations_offline() -> None:
    context.configure(url=sync_url(), target_metadata=target_metadata, literal_binds=True, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    url = sync_url()
    connectable = context.config.attributes.get("connection")
    if connectable is None:
        engine = create_engine(url, poolclass=pool.NullPool)
        with engine.connect() as conn:
            _run(conn, url)
    else:
        _run(connectable, url)


def _run(conn, url: str) -> None:
    context.configure(connection=conn, target_metadata=target_metadata, render_as_batch=url.startswith("sqlite"),
                      compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
