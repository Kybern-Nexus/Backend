"""Align ten-photo gallery API, database and public projection limits."""

from alembic import op

revision = "c03b20261117b"
down_revision = "c03a20261117a"
branch_labels = depends_on = None


def upgrade():
    op.drop_constraint(
        "ck_product_photo_position", "catalog_product_photos", type_="check"
    )
    op.create_check_constraint(
        "ck_product_photo_position",
        "catalog_product_photos",
        "position >= 0 AND position < 10",
    )


def downgrade():
    # Do not silently discard the merchant's ninth or tenth photo on rollback.
    op.execute(
        """DO $$ BEGIN IF EXISTS (SELECT 1 FROM catalog_product_photos WHERE position >= 8) THEN RAISE EXCEPTION 'Reduce galleries to eight photos before downgrading'; END IF; END $$"""
    )
    op.drop_constraint(
        "ck_product_photo_position", "catalog_product_photos", type_="check"
    )
    op.create_check_constraint(
        "ck_product_photo_position",
        "catalog_product_photos",
        "position >= 0 AND position < 8",
    )
