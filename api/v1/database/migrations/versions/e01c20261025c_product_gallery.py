"""Explicit owned product gallery; retain legacy cover fallback without guessing history."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "e01c20261025c"
down_revision = "e01b20261025b"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "catalog_media_assets",
        sa.Column("upload_command_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "catalog_media_assets",
        sa.Column("upload_fingerprint", sa.String(64), nullable=True),
    )
    op.create_unique_constraint(
        "uq_media_upload_command",
        "catalog_media_assets",
        ["product_id", "upload_command_id"],
    )
    op.create_table(
        "catalog_product_photos",
        sa.Column(
            "product_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("catalog_products.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "asset_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("catalog_media_assets.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "position >= 0 AND position < 8", name="ck_product_photo_position"
        ),
    )


def downgrade():
    op.execute(
        """DO $$ BEGIN IF EXISTS (SELECT 1 FROM catalog_media_assets WHERE upload_command_id IS NOT NULL) THEN RAISE EXCEPTION 'Export durable upload receipts before downgrading'; END IF; IF EXISTS (SELECT 1 FROM catalog_product_photos GROUP BY product_id HAVING count(*) > 1) THEN RAISE EXCEPTION 'Export multi-photo galleries before downgrading'; END IF; END $$"""
    )
    op.drop_table("catalog_product_photos")
    op.drop_constraint(
        "uq_media_upload_command", "catalog_media_assets", type_="unique"
    )
    op.drop_column("catalog_media_assets", "upload_command_id")
    op.drop_column("catalog_media_assets", "upload_fingerprint")
