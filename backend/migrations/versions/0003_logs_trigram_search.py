"""trigram GIN indexes for log substring search (PostgreSQL only)

`/logs/search` runs `message ILIKE '%term%' OR source ILIKE '%term%'`. A B-tree cannot serve a
leading-wildcard pattern, so PostgreSQL scans every row. pg_trgm splits text into 3-character
grams; a GIN index over them lets the planner find candidate rows for patterns of ≥ 3 characters
and combine both columns with a BitmapOr. On SQLite (development) this migration is a no-op.

Revision ID: 0003
Revises: 0002
"""
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def _available(bind) -> bool:
    return bind.execute(sa.text("SELECT 1 FROM pg_available_extensions WHERE name = 'pg_trgm'")).first() is not None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql" or not _available(bind):
        return
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.execute("CREATE INDEX IF NOT EXISTS ix_logs_message_trgm ON logs USING gin (message gin_trgm_ops)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_logs_source_trgm ON logs USING gin (source gin_trgm_ops)")


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    op.execute("DROP INDEX IF EXISTS ix_logs_source_trgm")
    op.execute("DROP INDEX IF EXISTS ix_logs_message_trgm")
