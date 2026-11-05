"""Bounded lookups for assigned review history and command recovery."""

from alembic import op

revision = "e04c20261105c"
down_revision = "e04b20261105b"
branch_labels = depends_on = None


def upgrade():
    op.execute(
        "CREATE INDEX ix_support_audit_reference ON support_staff_audit((facts->>'reference'))"
    )
    op.execute(
        "CREATE INDEX ix_support_audit_command ON support_staff_audit((facts->>'command_id'))"
    )


def downgrade():
    op.execute("DROP INDEX ix_support_audit_command")
    op.execute("DROP INDEX ix_support_audit_reference")
