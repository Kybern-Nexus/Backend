"""Index store-scoped live credit uses for seller refund obligation checks."""

from alembic import op

revision = "c03n20261118n"
down_revision = "c03m20261118m"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index(
        "ix_store_credit_use_store_state",
        "commerce_store_credit_uses",
        ["store_id", "state"],
    )


def downgrade():
    op.drop_index("ix_store_credit_use_store_state", "commerce_store_credit_uses")
