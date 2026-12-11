"""Durable analysis publication and server-scoped telemetry idempotency."""
from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("metrics") as batch:
        batch.drop_constraint("uq_metrics_event_id", type_="unique")
        batch.create_unique_constraint("uq_metrics_server_event", ["server_id", "event_id"])
    op.create_table(
        "analysis_outbox",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("server_id", sa.String(32), sa.ForeignKey("servers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("event_ids", sa.JSON(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("last_error", sa.String(120)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_outbox_ready", "analysis_outbox", ["published_at", "available_at", "id"])
    op.create_index("ix_outbox_server_pending", "analysis_outbox", ["server_id", "published_at", "id"])


def downgrade() -> None:
    # Restoring the V1 global key requires unique event IDs across servers.
    # Fail before changing any schema when that invariant no longer holds.
    bind = op.get_bind()
    if bind.execute(sa.text("SELECT event_id FROM metrics GROUP BY event_id HAVING count(*) > 1 LIMIT 1")).first():
        raise ValueError("Cannot downgrade: different servers have reported the same event ID")
    if bind.execute(sa.text("SELECT id FROM analysis_outbox WHERE completed_at IS NULL LIMIT 1")).first():
        raise ValueError("Drain outstanding analysis before downgrading")
    with op.batch_alter_table("metrics") as batch:
        batch.drop_constraint("uq_metrics_server_event", type_="unique")
        batch.create_unique_constraint("uq_metrics_event_id", ["event_id"])
    op.drop_table("analysis_outbox")
