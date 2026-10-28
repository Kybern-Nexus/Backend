"""Frozen release work, retained provider observations and controlled review audit."""

from alembic import op

revision = "t03e20261027e"
down_revision = "t03d20261027d"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE commerce_release_intents (
      id UUID PRIMARY KEY, order_id UUID NOT NULL REFERENCES commerce_checkout_orders(id) ON DELETE CASCADE,
      item_id UUID NOT NULL REFERENCES commerce_ledger_items(id) ON DELETE CASCADE,
      provider VARCHAR(60) NOT NULL, reference VARCHAR(80) NOT NULL UNIQUE, coverage_version UUID NOT NULL,
      cumulative_quantity NUMERIC(24,6) NOT NULL, amount_minor BIGINT NOT NULL, fingerprint VARCHAR(64) NOT NULL,
      state VARCHAR(24) NOT NULL, created_at TIMESTAMPTZ NOT NULL, submitted_at TIMESTAMPTZ,operation_id VARCHAR(200),
      lease_id UUID,lease_until TIMESTAMPTZ,recovery_id UUID,attempts INT NOT NULL,reason VARCHAR(60),
      CONSTRAINT uq_release_intent_snapshot UNIQUE(item_id,coverage_version,cumulative_quantity),
      CONSTRAINT ck_release_intent_state CHECK(state IN ('prepared','submitting','unknown','pending','waiting_provider','approved','failed','cancelled','needs_review')),
      CONSTRAINT ck_release_intent_bounds CHECK(cumulative_quantity>0 AND cumulative_quantity<=1000000000000 AND amount_minor>=0 AND amount_minor<=9007199254740991 AND attempts>=0))""")
    op.execute(
        "CREATE INDEX ix_commerce_release_intents_order_id ON commerce_release_intents(order_id)"
    )
    op.execute(
        "CREATE INDEX ix_commerce_release_intents_item_id ON commerce_release_intents(item_id)"
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_active_release_intent ON commerce_release_intents(item_id) WHERE state IN ('prepared','submitting','unknown','pending','waiting_provider')"
    )
    op.execute("""CREATE TABLE commerce_release_responses (
      id UUID PRIMARY KEY,intent_id UUID NOT NULL REFERENCES commerce_release_intents(id) ON DELETE CASCADE,
      provider VARCHAR(60) NOT NULL,event_id VARCHAR(200) NOT NULL,fingerprint VARCHAR(64) NOT NULL,facts JSONB NOT NULL,recorded_at TIMESTAMPTZ NOT NULL,
      CONSTRAINT uq_release_response_event UNIQUE(intent_id,provider,event_id,fingerprint))""")
    op.execute(
        "CREATE INDEX ix_commerce_release_responses_intent_id ON commerce_release_responses(intent_id)"
    )
    op.execute("""CREATE TABLE commerce_finance_cases (
      id UUID PRIMARY KEY,target_kind VARCHAR(16) NOT NULL,target_id UUID NOT NULL,
      store_id UUID NOT NULL REFERENCES stores(id) ON DELETE CASCADE,provider VARCHAR(60) NOT NULL,reason VARCHAR(60) NOT NULL,
      state VARCHAR(24) NOT NULL,financial_hold BOOLEAN NOT NULL,revision INT NOT NULL,created_at TIMESTAMPTZ NOT NULL,
      CONSTRAINT uq_finance_case_target UNIQUE(target_kind,target_id),
      CONSTRAINT ck_finance_case_state CHECK(target_kind IN ('release','payout') AND state IN ('open','under_review','awaiting_provider','held') AND revision>=0))""")
    op.execute(
        "CREATE INDEX ix_commerce_finance_cases_store_id ON commerce_finance_cases(store_id)"
    )
    op.execute("""CREATE TABLE commerce_finance_case_events (
      id UUID PRIMARY KEY,case_id UUID NOT NULL REFERENCES commerce_finance_cases(id) ON DELETE CASCADE,
      client_id UUID NOT NULL,actor_id UUID REFERENCES users(id),action VARCHAR(32) NOT NULL,reason_code VARCHAR(60),fingerprint VARCHAR(64) NOT NULL,
      evidence_id UUID,evidence_kind VARCHAR(24),occurred_at TIMESTAMPTZ NOT NULL,CONSTRAINT uq_finance_case_command UNIQUE(case_id,client_id))""")
    op.execute("""CREATE TABLE commerce_payout_statement_audits (
      id UUID PRIMARY KEY,provider VARCHAR(60) NOT NULL,statement_id VARCHAR(200) NOT NULL,fingerprint VARCHAR(64) NOT NULL,
      window_start TIMESTAMPTZ NOT NULL,window_end TIMESTAMPTZ NOT NULL CHECK(window_end>window_start),report JSONB NOT NULL,created_at TIMESTAMPTZ NOT NULL,
      CONSTRAINT uq_payout_statement_id UNIQUE(provider,statement_id))""")
    op.execute("""INSERT INTO commerce_finance_cases(id,target_kind,target_id,store_id,provider,reason,state,financial_hold,revision,created_at)
      SELECT gen_random_uuid(),'payout',id,store_id,provider,'existing_reconciliation','open',reconciliation_required,0,now()
      FROM commerce_payout_requests p WHERE reconciliation_required OR EXISTS(SELECT 1 FROM commerce_payout_dispatch d WHERE d.payout_id=p.id AND d.phase='needs_review')""")
    for table in [
        "commerce_release_responses",
        "commerce_finance_case_events",
        "commerce_payout_statement_audits",
    ]:
        op.execute(
            f"CREATE TRIGGER immutable_orchestration_audit BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION guard_payment_audit()"
        )
    for table in ["commerce_release_intents", "commerce_finance_cases"]:
        op.execute(
            f"CREATE TRIGGER protected_orchestration_delete BEFORE DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION guard_payment_audit()"
        )
    op.execute("""CREATE FUNCTION guard_release_intent() RETURNS trigger AS $$ BEGIN
      IF TG_OP='INSERT' THEN
        IF NEW.state<>'prepared' OR NEW.submitted_at IS NOT NULL OR NEW.attempts<>0 OR NOT EXISTS(
          SELECT 1 FROM commerce_ledger_items i JOIN commerce_payment_attempts a ON a.id=i.attempt_id WHERE i.id=NEW.item_id AND i.order_id=NEW.order_id AND a.provider=NEW.provider AND NEW.cumulative_quantity<=i.quantity AND NEW.amount_minor<=i.seller_net_minor)
          THEN RAISE EXCEPTION 'Invalid prepared release'; END IF;
      ELSE
        IF (to_jsonb(NEW)-ARRAY['state','submitted_at','operation_id','lease_id','lease_until','recovery_id','attempts','reason'])
          IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['state','submitted_at','operation_id','lease_id','lease_until','recovery_id','attempts','reason'])
          OR NEW.attempts<OLD.attempts OR (OLD.submitted_at IS NOT NULL AND OLD.submitted_at IS DISTINCT FROM NEW.submitted_at)
          OR (OLD.operation_id IS NOT NULL AND OLD.operation_id IS DISTINCT FROM NEW.operation_id)
          OR (OLD.state IN ('approved','failed','cancelled','needs_review') AND NEW.state NOT IN (OLD.state,'needs_review'))
          THEN RAISE EXCEPTION 'Invalid release intent mutation'; END IF;
      END IF;RETURN NEW;END;$$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER guarded_release_intent BEFORE INSERT OR UPDATE ON commerce_release_intents FOR EACH ROW EXECUTE FUNCTION guard_release_intent()"
    )
    op.execute("""CREATE FUNCTION guard_finance_case() RETURNS trigger AS $$ BEGIN
      IF (to_jsonb(NEW)-ARRAY['state','revision','financial_hold']) IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['state','revision','financial_hold'])
        OR (OLD.financial_hold AND NOT NEW.financial_hold) OR NEW.revision<OLD.revision OR NEW.revision>OLD.revision+1
        THEN RAISE EXCEPTION 'Invalid case mutation'; END IF;RETURN NEW;END;$$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER guarded_finance_case BEFORE UPDATE ON commerce_finance_cases FOR EACH ROW EXECUTE FUNCTION guard_finance_case()"
    )


def downgrade():
    op.execute(
        "DO $$ BEGIN IF EXISTS(SELECT 1 FROM commerce_release_intents) OR EXISTS(SELECT 1 FROM commerce_finance_cases) OR EXISTS(SELECT 1 FROM commerce_payout_statement_audits) THEN RAISE EXCEPTION 'Reconcile release work and support audit before rollback'; END IF; END $$"
    )
    for table in [
        "commerce_finance_case_events",
        "commerce_finance_cases",
        "commerce_release_responses",
        "commerce_release_intents",
        "commerce_payout_statement_audits",
    ]:
        op.drop_table(table)
    op.execute("DROP FUNCTION guard_finance_case()")
    op.execute("DROP FUNCTION guard_release_intent()")
