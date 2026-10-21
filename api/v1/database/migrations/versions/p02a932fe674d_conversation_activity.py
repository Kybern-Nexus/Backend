"""Fence model inference against every new message, independent of UUID ordering.

Revision ID: p02a932fe674d
Revises: p03b821ed563c
"""

from alembic import op

revision = "p02a932fe674d"
down_revision = "p03b821ed563c"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(
        "ALTER TABLE store_conversations ADD COLUMN message_version BIGINT NOT NULL DEFAULT 0 CHECK(message_version>=0)"
    )
    op.execute("""UPDATE store_conversations c SET message_version=(
        SELECT count(*) FROM store_conversation_messages m WHERE m.conversation_id=c.id)""")
    op.execute("""CREATE FUNCTION advance_conversation_activity() RETURNS trigger AS $$
        BEGIN UPDATE store_conversations SET message_version=message_version+1 WHERE id=NEW.conversation_id;
        RETURN NEW; END; $$ LANGUAGE plpgsql""")
    op.execute("""CREATE TRIGGER advance_conversation_activity AFTER INSERT ON store_conversation_messages
        FOR EACH ROW EXECUTE FUNCTION advance_conversation_activity()""")


def downgrade():
    op.execute(
        "DROP TRIGGER advance_conversation_activity ON store_conversation_messages"
    )
    op.execute("DROP FUNCTION advance_conversation_activity()")
    op.drop_column("store_conversations", "message_version")
