"""Trusted eligibility, exact payout earmarks and append-only provider evidence."""

from alembic import op

revision = "t03b20261027b"
down_revision = "t03a20261027a"
branch_labels = None
depends_on = None


def upgrade():
    # Bind explicit historical table definitions, not application metadata, below.
    op.execute("""CREATE TABLE commerce_payout_eligibility (
      id UUID PRIMARY KEY, store_id UUID NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
      provider VARCHAR(60) NOT NULL, beneficiary_token VARCHAR(200) NOT NULL, event_id VARCHAR(200) NOT NULL,
      fingerprint VARCHAR(64) NOT NULL, observed_at TIMESTAMPTZ NOT NULL, expires_at TIMESTAMPTZ NOT NULL CHECK(expires_at>observed_at),
      facts JSONB NOT NULL, recorded_at TIMESTAMPTZ NOT NULL, CONSTRAINT uq_payout_eligibility_event UNIQUE(provider,event_id))""")
    op.execute(
        "CREATE INDEX ix_payout_eligibility_scope ON commerce_payout_eligibility(store_id,provider,beneficiary_token,observed_at)"
    )
    op.execute("""CREATE TABLE commerce_payout_requests (
      id UUID PRIMARY KEY, store_id UUID NOT NULL REFERENCES stores(id) ON DELETE CASCADE, client_id UUID NOT NULL,
      provider VARCHAR(60) NOT NULL, reference VARCHAR(80) NOT NULL, beneficiary_token VARCHAR(200) NOT NULL,
      eligibility_id UUID NOT NULL REFERENCES commerce_payout_eligibility(id) ON DELETE CASCADE,
      fingerprint VARCHAR(64) NOT NULL, quote JSONB NOT NULL, amount_minor BIGINT NOT NULL,
      fee_minor BIGINT NOT NULL, bank_net_minor BIGINT NOT NULL, currency VARCHAR(3) NOT NULL CHECK(currency='NGN'),
      state VARCHAR(24) NOT NULL, created_at TIMESTAMPTZ NOT NULL, submitted_at TIMESTAMPTZ,
      last_observed_at TIMESTAMPTZ, external_operation_id VARCHAR(100), reconciliation_required BOOLEAN NOT NULL,
      restored_at TIMESTAMPTZ,
      CONSTRAINT uq_payout_command UNIQUE(store_id,client_id), CONSTRAINT uq_payout_reference UNIQUE(provider,reference),
      CONSTRAINT uq_payout_external_operation UNIQUE(provider,external_operation_id),
      CONSTRAINT ck_payout_money CHECK(amount_minor>0 AND amount_minor<=9007199254740991 AND fee_minor>=0 AND bank_net_minor>0 AND fee_minor+bank_net_minor=amount_minor),
      CONSTRAINT ck_payout_state CHECK(state IN ('requested','submitting','unknown','pending','succeeded','failed','reversed')))""")
    op.execute(
        "CREATE INDEX ix_commerce_payout_requests_store_id ON commerce_payout_requests(store_id)"
    )
    op.execute("""CREATE TABLE commerce_payout_allocations (
      payout_id UUID NOT NULL REFERENCES commerce_payout_requests(id) ON DELETE CASCADE,
      item_id UUID NOT NULL REFERENCES commerce_ledger_items(id) ON DELETE CASCADE,
      amount_minor BIGINT NOT NULL CONSTRAINT ck_payout_allocation_amount CHECK(amount_minor>0 AND amount_minor<=9007199254740991), PRIMARY KEY(payout_id,item_id))""")
    op.execute("""CREATE TABLE commerce_payout_receipts (
      id UUID PRIMARY KEY, payout_id UUID NOT NULL REFERENCES commerce_payout_requests(id) ON DELETE CASCADE,
      provider VARCHAR(60) NOT NULL, event_id VARCHAR(200) NOT NULL, fingerprint VARCHAR(64) NOT NULL,
      outcome VARCHAR(16) NOT NULL CHECK(outcome IN ('pending','succeeded','failed','reversed')), facts JSONB NOT NULL,
      recorded_at TIMESTAMPTZ NOT NULL, CONSTRAINT uq_payout_receipt_event UNIQUE(provider,event_id))""")
    op.execute(
        "CREATE INDEX ix_commerce_payout_receipts_payout_id ON commerce_payout_receipts(payout_id)"
    )
    op.execute("""CREATE TABLE commerce_payout_conflicts (
      id UUID PRIMARY KEY, payout_id UUID NOT NULL REFERENCES commerce_payout_requests(id) ON DELETE CASCADE,
      provider VARCHAR(60) NOT NULL, event_id VARCHAR(200) NOT NULL, fingerprint VARCHAR(64) NOT NULL,
      reason VARCHAR(60) NOT NULL, recorded_at TIMESTAMPTZ NOT NULL,
      CONSTRAINT uq_payout_conflict_fact UNIQUE(payout_id,provider,event_id,fingerprint))""")
    op.execute(
        "CREATE INDEX ix_commerce_payout_conflicts_payout_id ON commerce_payout_conflicts(payout_id)"
    )
    for table in [
        "commerce_payout_eligibility",
        "commerce_payout_allocations",
        "commerce_payout_receipts",
        "commerce_payout_conflicts",
    ]:
        op.execute(
            f"CREATE TRIGGER immutable_payout_audit BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION guard_payment_audit()"
        )
    op.execute(
        "CREATE TRIGGER protected_payout_request BEFORE DELETE ON commerce_payout_requests FOR EACH ROW EXECUTE FUNCTION guard_payment_audit()"
    )
    op.execute("""CREATE FUNCTION guard_payout_request() RETURNS trigger AS $$ BEGIN
      IF TG_OP='INSERT' THEN
        IF NEW.state<>'requested' OR NEW.reconciliation_required OR NEW.submitted_at IS NOT NULL OR NOT EXISTS(
          SELECT 1 FROM commerce_payout_eligibility e WHERE e.id=NEW.eligibility_id AND e.store_id=NEW.store_id AND e.provider=NEW.provider
          AND e.beneficiary_token=NEW.beneficiary_token AND e.observed_at<=NEW.created_at AND e.expires_at>NEW.created_at
          AND e.facts->>'kyc_verified'='true' AND e.facts->>'bank_verified'='true' AND e.facts->>'revoked'='false')
          THEN RAISE EXCEPTION 'Verified payout request required'; END IF;
      ELSE
        IF (to_jsonb(NEW)-ARRAY['state','submitted_at','last_observed_at','external_operation_id','reconciliation_required','restored_at'])
          IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['state','submitted_at','last_observed_at','external_operation_id','reconciliation_required','restored_at'])
          OR (OLD.reconciliation_required AND NOT NEW.reconciliation_required)
          OR (OLD.external_operation_id IS NOT NULL AND OLD.external_operation_id IS DISTINCT FROM NEW.external_operation_id)
          OR (OLD.submitted_at IS NOT NULL AND OLD.submitted_at IS DISTINCT FROM NEW.submitted_at)
          OR (OLD.restored_at IS NOT NULL AND OLD.restored_at IS DISTINCT FROM NEW.restored_at)
          OR (OLD.last_observed_at IS NOT NULL AND (NEW.last_observed_at IS NULL OR NEW.last_observed_at<OLD.last_observed_at))
          OR NOT (OLD.state=NEW.state OR
            (OLD.state='requested' AND NEW.state IN ('submitting','failed')) OR
            (OLD.state IN ('submitting','unknown','pending') AND NEW.state IN ('unknown','pending','succeeded','failed')) OR
            (OLD.state='succeeded' AND NEW.state='reversed')) THEN RAISE EXCEPTION 'Invalid payout mutation'; END IF;
      END IF; RETURN NEW; END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER guarded_payout_request BEFORE INSERT OR UPDATE ON commerce_payout_requests FOR EACH ROW EXECUTE FUNCTION guard_payout_request()"
    )
    op.execute("""CREATE FUNCTION guard_payout_allocation() RETURNS trigger AS $$ BEGIN
      IF NOT EXISTS(SELECT 1 FROM commerce_payout_requests p JOIN commerce_ledger_items i ON i.id=NEW.item_id
        JOIN commerce_checkout_orders o ON o.id=i.order_id JOIN commerce_payment_attempts a ON a.id=i.attempt_id
        WHERE p.id=NEW.payout_id AND p.state='requested' AND p.store_id=o.store_id AND p.provider=a.provider
        AND NEW.amount_minor+COALESCE((SELECT SUM(x.amount_minor) FROM commerce_payout_allocations x WHERE x.payout_id=p.id),0)<=p.amount_minor)
        THEN RAISE EXCEPTION 'Payout allocation scope mismatch'; END IF; RETURN NEW; END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER scoped_payout_allocation BEFORE INSERT ON commerce_payout_allocations FOR EACH ROW EXECUTE FUNCTION guard_payout_allocation()"
    )
    op.execute(
        "ALTER TABLE commerce_ledger_journals DROP CONSTRAINT IF EXISTS ck_ledger_kind"
    )
    op.execute(
        "ALTER TABLE commerce_ledger_journals DROP CONSTRAINT IF EXISTS commerce_ledger_journals_kind_check"
    )
    op.execute(
        "ALTER TABLE commerce_ledger_journals ADD CONSTRAINT ck_ledger_kind CHECK(kind IN ('funding','refund','sale_allocation','proceeds_transfer','payout_settlement','payout_reversal'))"
    )


def downgrade():
    op.execute(
        "DO $$ BEGIN IF EXISTS(SELECT 1 FROM commerce_payout_eligibility) OR EXISTS(SELECT 1 FROM commerce_payout_requests) OR EXISTS(SELECT 1 FROM commerce_ledger_journals WHERE kind IN ('payout_settlement','payout_reversal')) THEN RAISE EXCEPTION 'Reconcile payout history before rollback'; END IF; END $$"
    )
    for table in [
        "commerce_payout_conflicts",
        "commerce_payout_receipts",
        "commerce_payout_allocations",
        "commerce_payout_requests",
        "commerce_payout_eligibility",
    ]:
        op.drop_table(table)
    op.execute("DROP FUNCTION guard_payout_allocation()")
    op.execute("DROP FUNCTION guard_payout_request()")
    op.execute(
        "ALTER TABLE commerce_ledger_journals DROP CONSTRAINT IF EXISTS ck_ledger_kind"
    )
    op.execute(
        "ALTER TABLE commerce_ledger_journals DROP CONSTRAINT IF EXISTS commerce_ledger_journals_kind_check"
    )
    op.execute(
        "ALTER TABLE commerce_ledger_journals ADD CONSTRAINT ck_ledger_kind CHECK(kind IN ('funding','refund','sale_allocation','proceeds_transfer'))"
    )
