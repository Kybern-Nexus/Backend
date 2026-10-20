"""Preserve original authentication time through session identity rotation."""

from alembic import op
import sqlalchemy as sa

revision = "a86b1254c3e7"
down_revision = "f75a0143b2d6"
branch_labels = depends_on = None


def upgrade():
    # Pre-cutover draft sessions have no trustworthy authentication timestamp.
    op.execute("UPDATE browser_sessions SET revoked_at = COALESCE(revoked_at, now())")
    op.add_column(
        "browser_sessions",
        sa.Column(
            "authenticated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.alter_column("browser_sessions", "authenticated_at", server_default=None)


def downgrade():
    op.drop_column("browser_sessions", "authenticated_at")
