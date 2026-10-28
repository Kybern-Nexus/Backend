"""Retain normalized contradictory payout facts for controlled review."""

from alembic import op

revision = "t03f20261027f"
down_revision = "t03e20261027e"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE commerce_payout_conflicts ADD COLUMN facts JSONB")


def downgrade():
    op.execute(
        "DO $$ BEGIN IF EXISTS(SELECT 1 FROM commerce_payout_conflicts WHERE facts IS NOT NULL) THEN RAISE EXCEPTION 'Preserve contradictory payout evidence before rollback'; END IF; END $$"
    )
    op.execute("ALTER TABLE commerce_payout_conflicts DROP COLUMN facts")
