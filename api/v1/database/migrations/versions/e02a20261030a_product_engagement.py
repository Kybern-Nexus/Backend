"""Durable account likes and private saves."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID

revision = "e02a20261030a"
down_revision = "t05g20261029g"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "product_engagement",
        sa.Column(
            "user_id",
            UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "product_id",
            UUID(as_uuid=True),
            sa.ForeignKey("catalog_products.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("kind", sa.String(8), primary_key=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "kind IN ('like','save')", name="ck_product_engagement_kind"
        ),
    )
    op.create_index(
        "ix_product_engagement_count", "product_engagement", ["product_id", "kind"]
    )


def downgrade():
    op.drop_table("product_engagement")
