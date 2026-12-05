"""Per-user conversation read cursors for unread message counts."""

from alembic import op

revision = "c02d20261205"
down_revision = "p02f20261203"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(
        """CREATE TABLE store_conversation_reads (
        conversation_id UUID NOT NULL REFERENCES store_conversations(id) ON DELETE CASCADE,
        user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        last_read_version BIGINT NOT NULL DEFAULT 0,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        PRIMARY KEY (conversation_id, user_id)
    )"""
    )
    op.execute(
        "CREATE INDEX ix_store_conversation_reads_user ON store_conversation_reads(user_id)"
    )


def downgrade():
    op.drop_table("store_conversation_reads")
