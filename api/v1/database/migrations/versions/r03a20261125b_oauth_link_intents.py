"""Browser-bound Google linking after independent password confirmation."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "r03a20261125b"
down_revision = "t02e20261125a"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "browser_oauth_link_intents",
        sa.Column("token_digest", sa.String(64), primary_key=True),
        sa.Column("browser_digest", sa.String(64), nullable=False),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("subject", sa.String(255), nullable=False),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True)),
    )
    op.create_index(
        "ix_browser_oauth_link_intents_user_id",
        "browser_oauth_link_intents",
        ["user_id"],
    )


def downgrade():
    # Completed challenges are durable explicit-link proof; do not erase it.
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM browser_oauth_link_intents WHERE consumed_at IS NOT NULL) THEN
            RAISE EXCEPTION 'Completed Google link audit evidence prevents downgrade';
        END IF;
    END $$""")
    op.drop_table("browser_oauth_link_intents")
