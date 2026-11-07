"""Immutable operator receipts for notification recovery."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "e05e20261107e"
down_revision = "e05d20261106d"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "notification_recovery_audit",
        sa.Column("command_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("channel", sa.String(8), nullable=False),
        sa.Column("delivery_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("action", sa.String(24), nullable=False),
        sa.Column("operator_ref", sa.String(160), nullable=False),
        sa.Column("reason_code", sa.String(48), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("previous_state", sa.String(16), nullable=False),
        sa.Column("previous_attempts", sa.Integer(), nullable=False),
        sa.Column("previous_updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("result_state", sa.String(16), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "channel IN ('email','push')", name="ck_notification_recovery_channel"
        ),
        sa.CheckConstraint(
            "action IN ('retry_failed','suppress_uncertain')",
            name="ck_notification_recovery_action",
        ),
    )
    op.create_index(
        "ix_notification_recovery_delivery",
        "notification_recovery_audit",
        ["channel", "delivery_id"],
    )
    op.execute("""CREATE FUNCTION guard_notification_recovery() RETURNS trigger AS $$ BEGIN
      RAISE EXCEPTION 'Notification recovery audit is immutable'; END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER immutable_notification_recovery BEFORE UPDATE OR DELETE ON notification_recovery_audit FOR EACH ROW EXECUTE FUNCTION guard_notification_recovery()"
    )


def downgrade():
    op.execute(
        "DO $$ BEGIN IF EXISTS(SELECT 1 FROM notification_recovery_audit) THEN RAISE EXCEPTION 'Retain notification recovery audit before rollback'; END IF; END $$"
    )
    op.drop_table("notification_recovery_audit")
    op.execute("DROP FUNCTION guard_notification_recovery()")
