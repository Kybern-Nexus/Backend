"""Durable failover coordination, separate from billable invocation accounting."""

from alembic import op

revision = "p02f20261203"
down_revision = "t02k20261202"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE marts_model_route_runs (
        message_id UUID PRIMARY KEY REFERENCES store_conversation_messages(id) ON DELETE CASCADE,
        negotiation_id UUID NOT NULL, store_id UUID NOT NULL, buyer_id UUID NOT NULL,
        fence VARCHAR(64) NOT NULL, created_at TIMESTAMPTZ NOT NULL,
        deadline_at TIMESTAMPTZ NOT NULL,
        state VARCHAR(16) NOT NULL CHECK (state IN ('reserved','interpreted','unavailable','discarded')),
        result JSONB
    )""")
    op.execute(
        "CREATE INDEX ix_marts_route_retention ON marts_model_route_runs(created_at) WHERE state!='reserved' AND result IS NOT NULL"
    )


def downgrade():
    op.execute("""DO $$ BEGIN IF EXISTS (SELECT 1 FROM marts_model_route_runs) THEN
        RAISE EXCEPTION 'Archive Marts routing records before downgrade'; END IF; END $$""")
    op.drop_table("marts_model_route_runs")
