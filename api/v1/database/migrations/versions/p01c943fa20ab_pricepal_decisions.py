"""Idempotent, immutable deterministic PricePal decisions.

Revision ID: p01c943fa20ab
Revises: d04b832e91fa
"""

from alembic import op

revision = "p01c943fa20ab"
down_revision = "d04b832e91fa"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE pricepal_decisions (
        id UUID PRIMARY KEY, negotiation_id UUID NOT NULL REFERENCES store_negotiation_sessions(id) ON DELETE CASCADE,
        client_id UUID NOT NULL, epoch INTEGER NOT NULL CHECK(epoch>0),
        fingerprint VARCHAR(64) NOT NULL, request JSONB NOT NULL, memory JSONB NOT NULL,
        public JSONB NOT NULL, audit JSONB NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        CONSTRAINT uq_pricepal_command UNIQUE(negotiation_id,client_id))""")
    op.execute(
        "CREATE INDEX ix_pricepal_decisions_negotiation_id ON pricepal_decisions(negotiation_id,epoch DESC)"
    )
    op.execute(
        "CREATE TRIGGER immutable_pricepal_decision BEFORE UPDATE ON pricepal_decisions FOR EACH ROW EXECUTE FUNCTION guard_conversation_record()"
    )


def downgrade():
    op.execute("DROP TABLE pricepal_decisions")
