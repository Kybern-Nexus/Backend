"""Indexes for bounded PricePal public matching and scoped decision history.

Revision ID: p01f812bc901a
Revises: s01d054ab31bc
"""

from alembic import op

revision = "p01f812bc901a"
down_revision = "s01d054ab31bc"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index(
        "ix_catalog_product_comparison",
        "catalog_products",
        ["name", "category", "currency", "base_unit"],
    )
    op.create_index(
        "ix_pricepal_history",
        "pricepal_decisions",
        ["negotiation_id", "created_at", "id"],
    )


def downgrade():
    op.drop_index("ix_pricepal_history", table_name="pricepal_decisions")
    op.drop_index("ix_catalog_product_comparison", table_name="catalog_products")
