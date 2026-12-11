"""Durable delivery intents for diagnosis and document indexing."""
import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ai_outbox",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("resource_id", sa.String(32), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("failed_at", sa.DateTime(timezone=True)),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("last_error", sa.String(120)),
    )
    op.create_index("ix_ai_outbox_ready", "ai_outbox", ["available_at", "id"],
                    postgresql_where=sa.text("completed_at IS NULL AND failed_at IS NULL"),
                    sqlite_where=sa.text("completed_at IS NULL AND failed_at IS NULL"))


def downgrade() -> None:
    op.drop_table("ai_outbox")
