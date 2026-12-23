"""Add mobile_push_devices table for Expo push notifications."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "m05a20261223"
down_revision = "m04a20261222"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "mobile_push_devices",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("device_id", sa.String(128), nullable=False),
        sa.Column("platform", sa.String(16), nullable=False),
        sa.Column("expo_push_token", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint(
            "user_id", "device_id", name="uq_mobile_push_user_device"
        ),
    )
    op.create_index(
        "ix_mobile_push_devices_user_active",
        "mobile_push_devices",
        ["user_id", "revoked_at"],
    )


def downgrade():
    op.drop_index(
        "ix_mobile_push_devices_user_active", table_name="mobile_push_devices"
    )
    op.drop_table("mobile_push_devices")
