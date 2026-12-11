"""Latest validated detector snapshot per enrolled host."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table("detector_checkpoints",
                    sa.Column("server_id", sa.String(32), sa.ForeignKey("servers.id", ondelete="CASCADE"), primary_key=True),
                    sa.Column("state", sa.JSON().with_variant(JSONB(), "postgresql"), nullable=False))


def downgrade() -> None:
    op.drop_table("detector_checkpoints")
