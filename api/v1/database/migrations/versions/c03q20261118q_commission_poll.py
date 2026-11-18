"""Durable polling and persisted freshness fences for commission receipts."""

from alembic import op

revision = "c03q20261118q"
down_revision = "c03p20261118p"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE payluk_commission_polls (
            id UUID PRIMARY KEY,
            attempt_id UUID NOT NULL REFERENCES payluk_order_bindings(attempt_id),
            source_id UUID NOT NULL REFERENCES payluk_commission_observations(id),
            merchant_id BIGINT NOT NULL,
            provider_id VARCHAR(24) NOT NULL,
            credential_scope VARCHAR(64) NOT NULL,
            context_digest VARCHAR(64) NOT NULL,
            state VARCHAR(16) NOT NULL,
            attempts INTEGER NOT NULL,
            next_at TIMESTAMP WITH TIME ZONE NOT NULL,
            fresh_until TIMESTAMP WITH TIME ZONE NOT NULL,
            monitor_until TIMESTAMP WITH TIME ZONE NOT NULL,
            checked_at TIMESTAMP WITH TIME ZONE,
            observed_at TIMESTAMP WITH TIME ZONE,
            record_digest VARCHAR(64),
            encrypted_record TEXT,
            claim_id UUID,
            lease_until TIMESTAMP WITH TIME ZONE,
            event_id UUID REFERENCES outbox_events(id),
            reason VARCHAR(60),
            CONSTRAINT uq_payluk_commission_poll UNIQUE (merchant_id,provider_id),
            CONSTRAINT ck_payluk_commission_poll CHECK (merchant_id>0 AND attempts>=0 AND state IN ('ready','reading','review'))
        )
    """)
    op.create_index(
        "ix_payluk_commission_poll_due", "payluk_commission_polls", ["state", "next_at"]
    )
    op.create_index(
        "ix_payluk_commission_poll_attempt", "payluk_commission_polls", ["attempt_id"]
    )


def downgrade():
    op.execute(
        "DO $$ BEGIN IF EXISTS(SELECT 1 FROM payluk_commission_polls) THEN RAISE EXCEPTION 'Commission monitoring requires explicit archival before downgrade'; END IF; END $$"
    )
    op.drop_table("payluk_commission_polls")
