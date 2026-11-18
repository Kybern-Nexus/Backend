"""Index canonical provider resource identity for bound commission updates."""

import sqlalchemy as sa
from alembic import op

revision = "c03p20261118p"
down_revision = "c03o20261118o"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "payluk_verifications", sa.Column("canonical_resource_id", sa.String(24))
    )
    op.create_index(
        "ix_payluk_canonical_resource",
        "payluk_verifications",
        ["canonical_resource_id", "state"],
    )


def downgrade():
    op.drop_index("ix_payluk_canonical_resource", "payluk_verifications")
    op.drop_column("payluk_verifications", "canonical_resource_id")
