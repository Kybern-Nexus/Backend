"""Retain immutable canonical merchant commission observations."""

from alembic import op

revision = "c03o20261118o"
down_revision = "c03n20261118n"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE payluk_commission_observations (
            id UUID PRIMARY KEY,
            attempt_id UUID NOT NULL REFERENCES payluk_order_bindings(attempt_id),
            collection_id UUID REFERENCES commerce_commission_collections(id),
            merchant_id BIGINT NOT NULL,
            provider_id VARCHAR(24) NOT NULL,
            credential_scope VARCHAR(64) NOT NULL,
            canonical_digest VARCHAR(64) NOT NULL,
            encrypted_record TEXT NOT NULL,
            state VARCHAR(16) NOT NULL,
            reason VARCHAR(60),
            observed_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT uq_payluk_commission_observation UNIQUE (merchant_id,provider_id,canonical_digest),
            CONSTRAINT ck_payluk_commission_observation CHECK (merchant_id>0 AND
                ((state='recorded' AND collection_id IS NOT NULL AND reason IS NULL)
                OR (state='review' AND collection_id IS NULL AND reason IS NOT NULL)))
        )
    """)
    op.create_index(
        "ix_payluk_commission_attempt",
        "payluk_commission_observations",
        ["attempt_id", "observed_at"],
    )
    op.execute(
        "CREATE TRIGGER payluk_commission_immutable BEFORE UPDATE ON payluk_commission_observations FOR EACH ROW EXECUTE FUNCTION refund_fee_immutable()"
    )


def downgrade():
    op.execute(
        "DO $$ BEGIN IF EXISTS(SELECT 1 FROM payluk_commission_observations) THEN RAISE EXCEPTION 'Commission evidence requires explicit archival before downgrade'; END IF; END $$"
    )
    op.drop_table("payluk_commission_observations")
