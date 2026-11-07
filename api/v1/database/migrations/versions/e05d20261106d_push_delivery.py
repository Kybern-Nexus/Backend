"""Durable per-subscription Web Push attempts."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "e05d20261106d"
down_revision = "e05c20261106c"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "notification_push_deliveries",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "event_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("outbox_events.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "subscription_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("notification_push_subscriptions.id", ondelete="SET NULL"),
        ),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("lease_id", postgresql.UUID(as_uuid=True)),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
        sa.Column("recovery_id", postgresql.UUID(as_uuid=True)),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "state IN ('queued','running','accepted','failed','uncertain','suppressed')",
            name="ck_notification_push_state",
        ),
        sa.CheckConstraint("attempts >= 0", name="ck_notification_push_attempts"),
    )
    op.create_index(
        "ix_notification_push_state",
        "notification_push_deliveries",
        ["state", "available_at"],
    )


def downgrade():
    op.execute(
        "DO $$ BEGIN IF EXISTS(SELECT 1 FROM notification_push_deliveries) THEN RAISE EXCEPTION 'Retain push delivery records before rollback'; END IF; END $$"
    )
    op.drop_table("notification_push_deliveries")
