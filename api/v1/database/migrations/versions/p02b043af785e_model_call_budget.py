"""Shared model-call reservations and one invocation per buyer message."""

from alembic import op

revision = "p02b043af785e"
down_revision = "p02a932fe674d"
branch_labels = None
depends_on = None


def upgrade():
    # No cascading foreign keys: account/message deletion must not reset today's
    # financial/rate budget. Retention is handled separately from chat retention.
    op.execute("""CREATE TABLE pricepal_model_invocations (
        message_id UUID PRIMARY KEY,
        negotiation_id UUID NOT NULL, store_id UUID NOT NULL, buyer_id UUID NOT NULL,
        day DATE NOT NULL, created_at TIMESTAMPTZ NOT NULL, deadline_at TIMESTAMPTZ NOT NULL,
        reserved_microusd BIGINT NOT NULL CHECK(reserved_microusd>=0),
        provider VARCHAR(32) NOT NULL, model VARCHAR(100) NOT NULL,
        output_token_limit INTEGER NOT NULL CHECK(output_token_limit BETWEEN 128 AND 1024),
        fence VARCHAR(64) NOT NULL,
        state VARCHAR(16) NOT NULL CHECK(state IN ('reserved','interpreted','unavailable','discarded')),
        result JSONB
    )""")
    op.execute("CREATE INDEX ix_model_invocation_day ON pricepal_model_invocations(day)")
    op.execute("CREATE INDEX ix_model_invocation_buyer_time ON pricepal_model_invocations(buyer_id,created_at)")
    op.execute("CREATE INDEX ix_model_invocation_store_time ON pricepal_model_invocations(store_id,created_at)")


def downgrade():
    op.drop_table("pricepal_model_invocations")
