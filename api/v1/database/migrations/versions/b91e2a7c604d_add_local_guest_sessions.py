"""Add locally managed guest sessions.

Revision ID: b91e2a7c604d
Revises: a21fafc7b720
"""
from alembic import op
import sqlalchemy as sa

revision = "b91e2a7c604d"
down_revision = "a21fafc7b720"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "anonymous_sessions",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_index("ix_anonymous_sessions_expires_at", "anonymous_sessions", ["expires_at"])


def downgrade():
    op.drop_index("ix_anonymous_sessions_expires_at", table_name="anonymous_sessions")
    op.drop_table("anonymous_sessions")
