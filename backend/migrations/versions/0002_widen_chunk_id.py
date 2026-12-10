"""widen knowledge_chunks.id to 64 chars (ids are "<document_id>-<ordinal>")

Revision ID: 0002
Revises: 0001
"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("knowledge_chunks") as b:
        b.alter_column("id", type_=sa.String(64), existing_type=sa.String(32), existing_nullable=False)


def downgrade() -> None:
    with op.batch_alter_table("knowledge_chunks") as b:
        b.alter_column("id", type_=sa.String(32), existing_type=sa.String(64), existing_nullable=False)
