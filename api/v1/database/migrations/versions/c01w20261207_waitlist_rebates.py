"""Late waitlist provenance and honest commission rebate liabilities."""
from alembic import op

revision = "c01w20261207"
down_revision = "t02g20261206"
branch_labels = depends_on = None


def upgrade():
    op.execute("""CREATE TABLE commerce_benefit_links (
      merchant_id UUID PRIMARY KEY, email_digest VARCHAR(64) NOT NULL REFERENCES commerce_waitlist_entries(email_digest),
      activated_at TIMESTAMPTZ NOT NULL, source_ref VARCHAR(250) NOT NULL, linked_at TIMESTAMPTZ NOT NULL);
      CREATE TRIGGER immutable_benefit_link BEFORE UPDATE ON commerce_benefit_links FOR EACH ROW EXECUTE FUNCTION guard_payment_audit();
      ALTER TABLE payluk_commission_observations DROP CONSTRAINT ck_payluk_commission_observation;
      ALTER TABLE payluk_commission_observations ADD CONSTRAINT ck_payluk_commission_observation CHECK
        (merchant_id>0 AND ((state='recorded' AND collection_id IS NOT NULL AND reason IS NULL)
         OR (state='waiver_due' AND collection_id IS NULL AND reason IS NULL)
         OR (state='review' AND collection_id IS NULL AND reason IS NOT NULL)));
      CREATE TABLE commerce_commission_rebates (
        id UUID PRIMARY KEY, observation_id UUID NOT NULL UNIQUE REFERENCES payluk_commission_observations(id),
        attempt_id UUID NOT NULL REFERENCES commerce_payment_attempts(id),
        merchant_user_id UUID NOT NULL REFERENCES users(id), store_id UUID NOT NULL REFERENCES stores(id),
        merchant_id BIGINT NOT NULL, provider_id VARCHAR(24) NOT NULL, credential_scope VARCHAR(64) NOT NULL,
        amount_minor BIGINT NOT NULL, state VARCHAR(16) NOT NULL, reason VARCHAR(64), created_at TIMESTAMPTZ NOT NULL,
        CONSTRAINT uq_commission_rebate_origin UNIQUE(credential_scope,merchant_id,provider_id),
        CONSTRAINT ck_commission_rebate_state CHECK(amount_minor>0 AND merchant_id>0 AND
          ((state='pending' AND reason IS NULL) OR (state='review' AND reason IS NOT NULL))));
      CREATE FUNCTION guard_commission_rebate() RETURNS trigger AS $$ BEGIN
        IF TG_OP='UPDATE' THEN
          IF (to_jsonb(NEW)-'state'-'reason')<>(to_jsonb(OLD)-'state'-'reason') OR NEW.state<>'review' THEN
            RAISE EXCEPTION 'Rebate source and amount are immutable'; END IF;
        ELSE
          IF NOT EXISTS(SELECT 1 FROM payluk_commission_observations o
            JOIN commerce_payment_attempts p ON p.id=o.attempt_id
            JOIN commerce_checkout_orders c ON c.id=p.order_id JOIN stores s ON s.id=c.store_id
            WHERE o.id=NEW.observation_id AND o.state='waiver_due' AND o.attempt_id=NEW.attempt_id
              AND o.merchant_id=NEW.merchant_id AND o.provider_id=NEW.provider_id
              AND o.credential_scope=NEW.credential_scope AND c.store_id=NEW.store_id AND s.owner_id=NEW.merchant_user_id)
            THEN RAISE EXCEPTION 'Canonical scoped waiver observation required'; END IF;
        END IF;
        RETURN NEW; END; $$ LANGUAGE plpgsql;
      CREATE TRIGGER scoped_commission_rebate BEFORE INSERT OR UPDATE ON commerce_commission_rebates
        FOR EACH ROW EXECUTE FUNCTION guard_commission_rebate();""")


def downgrade():
    op.execute("""DO $$ BEGIN IF EXISTS(SELECT 1 FROM commerce_commission_rebates)
      OR EXISTS(SELECT 1 FROM commerce_benefit_links) OR EXISTS(SELECT 1 FROM payluk_commission_observations WHERE state='waiver_due')
      THEN RAISE EXCEPTION 'Preserve waitlist reconciliation and rebate evidence before downgrade'; END IF; END $$;
      DROP TABLE commerce_commission_rebates; DROP FUNCTION guard_commission_rebate();
      DROP TABLE commerce_benefit_links;
      ALTER TABLE payluk_commission_observations DROP CONSTRAINT ck_payluk_commission_observation;
      ALTER TABLE payluk_commission_observations ADD CONSTRAINT ck_payluk_commission_observation CHECK
        (merchant_id>0 AND ((state='recorded' AND collection_id IS NOT NULL AND reason IS NULL)
         OR (state='review' AND collection_id IS NULL AND reason IS NOT NULL)));""")
