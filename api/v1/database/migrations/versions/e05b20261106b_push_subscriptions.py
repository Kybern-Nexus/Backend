"""Encrypted subscriptions bound to the signed-in browser session."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "e05b20261106b"
down_revision = "e05a20261106a"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "notification_push_subscriptions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("endpoint_digest", sa.String(64), nullable=False, unique=True),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "session_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("browser_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("encrypted_subscription", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_notification_push_subscriptions_user_id",
        "notification_push_subscriptions",
        ["user_id"],
    )
    op.create_index(
        "ix_notification_push_subscriptions_session_id",
        "notification_push_subscriptions",
        ["session_id"],
    )


def downgrade():
    op.drop_table("notification_push_subscriptions")
