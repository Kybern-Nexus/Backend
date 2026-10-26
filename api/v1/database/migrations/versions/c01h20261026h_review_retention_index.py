"""Index expired checkout reviews for bounded retention scans."""

from alembic import op

revision = "c01h20261026h"
down_revision = "c01g20261026g"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index(
        "ix_checkout_reviews_expiry", "commerce_checkout_reviews", ["expires_at", "id"]
    )


def downgrade():
    op.drop_index("ix_checkout_reviews_expiry", table_name="commerce_checkout_reviews")
