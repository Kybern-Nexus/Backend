"""Reusable merchant-confirmed shipping profiles and collection details."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "t02e20261125a"
down_revision = "t03i20261124b"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "store_shipping_settings",
        sa.Column(
            "store_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("stores.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("config", postgresql.JSONB(), nullable=False),
        sa.CheckConstraint("revision>=0", name="ck_store_shipping_revision"),
    )


def downgrade():
    op.drop_table("store_shipping_settings")
