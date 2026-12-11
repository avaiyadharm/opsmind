"""Keep relay and retention scans bounded as completed rows accumulate."""
import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

PENDING = sa.text("completed_at IS NULL AND failed_at IS NULL")


def upgrade() -> None:
    op.create_index("ix_outbox_pending_host", "analysis_outbox", ["server_id", "id"],
                    postgresql_where=PENDING, sqlite_where=PENDING)
    op.create_index("ix_outbox_dispatchable", "analysis_outbox", ["available_at", "id"],
                    postgresql_where=PENDING, sqlite_where=PENDING)
    op.create_index("ix_outbox_completed_at", "analysis_outbox", ["completed_at"])
    op.create_index("ix_outbox_failed_at", "analysis_outbox", ["failed_at"])
    op.drop_index("ix_outbox_ready", table_name="analysis_outbox")
    op.drop_index("ix_outbox_server_pending", table_name="analysis_outbox")


def downgrade() -> None:
    op.create_index("ix_outbox_ready", "analysis_outbox", ["published_at", "available_at", "id"])
    op.create_index("ix_outbox_server_pending", "analysis_outbox", ["server_id", "published_at", "id"])
    for name in ("ix_outbox_pending_host", "ix_outbox_dispatchable", "ix_outbox_completed_at", "ix_outbox_failed_at"):
        op.drop_index(name, table_name="analysis_outbox")
