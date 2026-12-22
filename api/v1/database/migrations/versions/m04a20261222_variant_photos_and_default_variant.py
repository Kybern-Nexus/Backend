"""Add per-variant photos and featured default_variant_id on products."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "m04a20261222"
down_revision = "m03a20261213"
branch_labels = depends_on = None


def upgrade():
    op.add_column(
        "catalog_products",
        sa.Column(
            "default_variant_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
    )
    op.create_foreign_key(
        "fk_catalog_products_default_variant",
        "catalog_products",
        "catalog_variants",
        ["default_variant_id"],
        ["id"],
        ondelete="SET NULL",
    )

    op.add_column(
        "catalog_product_photos",
        sa.Column(
            "variant_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
    )
    op.create_index(
        "ix_catalog_product_photos_variant_id",
        "catalog_product_photos",
        ["variant_id"],
    )
    op.create_foreign_key(
        "fk_catalog_product_photos_variant",
        "catalog_product_photos",
        "catalog_variants",
        ["variant_id"],
        ["id"],
        ondelete="SET NULL",
    )

    op.drop_constraint(
        "ck_product_photo_position",
        "catalog_product_photos",
        type_="check",
    )
    op.create_check_constraint(
        "ck_product_photo_position",
        "catalog_product_photos",
        "position >= 0 AND position < 100",
    )


def downgrade():
    op.drop_constraint(
        "ck_product_photo_position",
        "catalog_product_photos",
        type_="check",
    )
    op.create_check_constraint(
        "ck_product_photo_position",
        "catalog_product_photos",
        "position >= 0 AND position < 10",
    )

    op.drop_constraint(
        "fk_catalog_product_photos_variant",
        "catalog_product_photos",
        type_="foreignkey",
    )
    op.drop_index(
        "ix_catalog_product_photos_variant_id",
        table_name="catalog_product_photos",
    )
    op.drop_column("catalog_product_photos", "variant_id")

    op.drop_constraint(
        "fk_catalog_products_default_variant",
        "catalog_products",
        type_="foreignkey",
    )
    op.drop_column("catalog_products", "default_variant_id")
