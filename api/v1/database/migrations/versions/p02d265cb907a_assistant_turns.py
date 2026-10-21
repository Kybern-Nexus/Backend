"""Durable queued assistant replies with explicit attribution."""
from alembic import op

revision = "p02d265cb907a"
down_revision = "p02c154ba896f"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE store_conversation_messages DROP CONSTRAINT ck_conversation_author")
    op.execute("ALTER TABLE store_conversation_messages ADD CONSTRAINT ck_conversation_author CHECK(author_kind IN ('buyer','seller','system','pricepal'))")
    op.execute("""CREATE TABLE pricepal_conversation_turns (
        message_id UUID PRIMARY KEY REFERENCES store_conversation_messages(id) ON DELETE CASCADE,
        negotiation_id UUID NOT NULL, buyer_id UUID NOT NULL,
        queued_epoch INTEGER NOT NULL CHECK(queued_epoch>0),
        queued_activity BIGINT NOT NULL CHECK(queued_activity>=0),
        state VARCHAR(16) NOT NULL CHECK(state IN ('queued','replied','unavailable','discarded')),
        response_message_id UUID UNIQUE REFERENCES store_conversation_messages(id) ON DELETE SET NULL,
        action JSONB, recovery_deadline_id UUID, created_at TIMESTAMPTZ NOT NULL
    )""")


def downgrade():
    op.drop_table("pricepal_conversation_turns")
    op.execute("ALTER TABLE store_conversation_messages DROP CONSTRAINT ck_conversation_author")
    # Intentionally fails if assistant history exists. Never erase or relabel it
    # merely to fit an older application schema.
    op.execute("ALTER TABLE store_conversation_messages ADD CONSTRAINT ck_conversation_author CHECK(author_kind IN ('buyer','seller','system'))")
