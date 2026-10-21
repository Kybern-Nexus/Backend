"""Snapshot per-call rates; older invocations intentionally retain unknown rates."""
from alembic import op

revision = "p02e376dca18b"
down_revision = "p02d265cb907a"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE pricepal_model_invocations ADD COLUMN input_rate_microusd BIGINT CHECK(input_rate_microusd>0)")
    op.execute("ALTER TABLE pricepal_model_invocations ADD COLUMN output_rate_microusd BIGINT CHECK(output_rate_microusd>0)")
    op.execute("CREATE INDEX ix_model_invocation_created ON pricepal_model_invocations(created_at)")
    op.execute("CREATE INDEX ix_model_invocation_active ON pricepal_model_invocations(deadline_at) WHERE state='reserved'")
    op.execute("CREATE INDEX ix_model_invocation_failure ON pricepal_model_invocations(provider,model,created_at) WHERE state='unavailable'")
    op.execute("CREATE INDEX ix_model_invocation_retention ON pricepal_model_invocations(created_at) WHERE state!='reserved' AND result IS NOT NULL")
    op.execute("CREATE INDEX ix_model_turn_queued ON pricepal_conversation_turns(created_at) WHERE state='queued'")


def downgrade():
    op.drop_index("ix_model_invocation_created", table_name="pricepal_model_invocations")
    op.drop_index("ix_model_invocation_retention", table_name="pricepal_model_invocations")
    op.drop_index("ix_model_turn_queued", table_name="pricepal_conversation_turns")
    op.drop_index("ix_model_invocation_failure", table_name="pricepal_model_invocations")
    op.drop_index("ix_model_invocation_active", table_name="pricepal_model_invocations")
    op.drop_column("pricepal_model_invocations", "output_rate_microusd")
    op.drop_column("pricepal_model_invocations", "input_rate_microusd")
