"""Order bindings, guarded stock consumption and durable payment uncertainty."""

from alembic import op

revision = "c02b20261026b"
down_revision = "c02a20261026a"
branch_labels = None
depends_on = None


def order_guard(expanded):
    states = (
        "'unpaid','cancelled','expired','payment_pending','paid','refund_required','refunded'"
        if expanded
        else "'unpaid','cancelled','expired'"
    )
    op.execute(
        "ALTER TABLE commerce_checkout_orders DROP CONSTRAINT ck_checkout_order_status"
    )
    op.execute(
        f"ALTER TABLE commerce_checkout_orders ADD CONSTRAINT ck_checkout_order_status CHECK(status IN ({states}))"
    )
    transitions = (
        """(OLD.status='unpaid' AND NEW.status IN ('cancelled','expired','payment_pending','paid','refund_required','refunded')) OR
      (OLD.status='payment_pending' AND NEW.status IN ('unpaid','paid','refund_required','refunded')) OR
      (OLD.status IN ('cancelled','expired') AND NEW.status='refund_required') OR
      (OLD.status='refund_required' AND NEW.status='refunded')"""
        if expanded
        else "OLD.status='unpaid' AND NEW.status IN ('cancelled','expired')"
    )
    op.execute(f"""CREATE OR REPLACE FUNCTION guard_unpaid_checkout_order() RETURNS trigger AS $$ BEGIN
      IF (to_jsonb(NEW)-'status') IS DISTINCT FROM (to_jsonb(OLD)-'status') THEN RAISE EXCEPTION 'Order terms are immutable'; END IF;
      IF NEW.status<>OLD.status AND NOT ({transitions}) THEN RAISE EXCEPTION 'Invalid order transition'; END IF;
      RETURN NEW; END; $$ LANGUAGE plpgsql""")


def upgrade():
    op.execute("""CREATE TABLE commerce_order_agreements (
      agreement_id UUID PRIMARY KEY REFERENCES negotiation_agreements(id),
      order_id UUID NOT NULL REFERENCES commerce_checkout_orders(id) ON DELETE CASCADE)""")
    op.execute(
        "CREATE INDEX ix_commerce_order_agreements_order_id ON commerce_order_agreements(order_id)"
    )
    op.execute("""CREATE TABLE commerce_payment_attempts (
      id UUID PRIMARY KEY, order_id UUID NOT NULL REFERENCES commerce_checkout_orders(id) ON DELETE CASCADE, client_id UUID NOT NULL,
      provider VARCHAR(60) NOT NULL, reference VARCHAR(80) NOT NULL, quote JSONB NOT NULL, fingerprint VARCHAR(64) NOT NULL,
      state VARCHAR(24) NOT NULL CHECK(state IN ('created','pending','unknown','failed','confirmed','review','refund_required','refunded')),
      settled_terms JSONB, created_at TIMESTAMPTZ NOT NULL, expires_at TIMESTAMPTZ NOT NULL CHECK(expires_at>created_at),
      CONSTRAINT uq_payment_command UNIQUE(order_id,client_id), CONSTRAINT uq_payment_provider_reference UNIQUE(provider,reference))""")
    op.execute(
        "CREATE INDEX ix_commerce_payment_attempts_order_id ON commerce_payment_attempts(order_id)"
    )
    op.execute("""CREATE TABLE commerce_payment_receipts (
      id UUID PRIMARY KEY, attempt_id UUID NOT NULL REFERENCES commerce_payment_attempts(id) ON DELETE CASCADE, provider VARCHAR(60) NOT NULL,
      event_id VARCHAR(200) NOT NULL, fingerprint VARCHAR(64) NOT NULL, outcome VARCHAR(16) NOT NULL, charge_id VARCHAR(100) NOT NULL, amount_minor BIGINT NOT NULL, currency VARCHAR(3) NOT NULL, received_at TIMESTAMPTZ NOT NULL,
      CONSTRAINT uq_payment_receipt UNIQUE(provider,event_id))""")
    op.execute(
        "CREATE INDEX ix_commerce_payment_receipts_attempt_id ON commerce_payment_receipts(attempt_id)"
    )
    op.execute("""CREATE TABLE commerce_stock_allocations (
      id UUID PRIMARY KEY, order_id UUID NOT NULL REFERENCES commerce_checkout_orders(id) ON DELETE CASCADE, variant_id UUID NOT NULL REFERENCES catalog_variants(id),
      quantity_base NUMERIC(24,6) NOT NULL CHECK(quantity_base>0 AND quantity_base<=1000000000000), created_at TIMESTAMPTZ NOT NULL,
      CONSTRAINT uq_order_stock_allocation UNIQUE(order_id,variant_id))""")
    op.execute("""CREATE TABLE commerce_payment_recoveries (
      attempt_id UUID NOT NULL REFERENCES commerce_payment_attempts(id) ON DELETE CASCADE, charge_id VARCHAR(100) NOT NULL, currency VARCHAR(3) NOT NULL, kind VARCHAR(24) NOT NULL CHECK(kind IN ('refund_required','manual_review')),
      reason VARCHAR(60) NOT NULL, amount_minor BIGINT NOT NULL CHECK(amount_minor>=0), state VARCHAR(16) NOT NULL CHECK(state IN ('open','resolved')),
      created_at TIMESTAMPTZ NOT NULL, resolved_at TIMESTAMPTZ, PRIMARY KEY(attempt_id,charge_id))""")
    op.execute("""CREATE FUNCTION guard_payment_attempt() RETURNS trigger AS $$ BEGIN
      IF (to_jsonb(NEW)-'state'-'settled_terms') IS DISTINCT FROM (to_jsonb(OLD)-'state'-'settled_terms') OR
        (OLD.settled_terms IS NOT NULL AND NEW.settled_terms IS DISTINCT FROM OLD.settled_terms) OR
        (NEW.state<>OLD.state AND NOT (
          (OLD.state IN ('created','pending','unknown','review') AND NEW.state IN ('pending','unknown','failed','confirmed','review','refund_required','refunded')) OR
          (OLD.state='failed' AND NEW.state IN ('confirmed','review','refund_required','refunded')) OR
          (OLD.state='refund_required' AND NEW.state='refunded')
        )) THEN RAISE EXCEPTION 'Invalid payment mutation'; END IF; RETURN NEW; END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER immutable_payment_attempt BEFORE UPDATE ON commerce_payment_attempts FOR EACH ROW EXECUTE FUNCTION guard_payment_attempt()"
    )
    op.execute("""CREATE FUNCTION guard_payment_audit() RETURNS trigger AS $$ BEGIN
      IF TG_OP='UPDATE' OR pg_trigger_depth()=1 THEN RAISE EXCEPTION 'Payment audit is immutable'; END IF; RETURN OLD; END; $$ LANGUAGE plpgsql""")
    for table in [
        "commerce_payment_receipts",
        "commerce_stock_allocations",
        "commerce_order_agreements",
    ]:
        op.execute(
            f"CREATE TRIGGER immutable_payment_audit BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION guard_payment_audit()"
        )
    op.execute("""CREATE FUNCTION guard_payment_recovery() RETURNS trigger AS $$ BEGIN
      IF (to_jsonb(NEW)-'state'-'resolved_at') IS DISTINCT FROM (to_jsonb(OLD)-'state'-'resolved_at') OR
        (NEW.state<>OLD.state AND NOT (OLD.state='open' AND NEW.state='resolved')) OR
        (OLD.resolved_at IS NOT NULL AND NEW.resolved_at IS DISTINCT FROM OLD.resolved_at) THEN RAISE EXCEPTION 'Invalid recovery mutation'; END IF; RETURN NEW; END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER immutable_payment_recovery BEFORE UPDATE ON commerce_payment_recoveries FOR EACH ROW EXECUTE FUNCTION guard_payment_recovery()"
    )
    op.execute(
        "ALTER TABLE commerce_stock_reservations DROP CONSTRAINT commerce_stock_reservations_state_check"
    )
    op.execute(
        "ALTER TABLE commerce_stock_reservations ADD CONSTRAINT commerce_stock_reservations_state_check CHECK(state IN ('active','released','expired','consumed'))"
    )
    op.execute(
        "ALTER TABLE commerce_stock_reservation_events DROP CONSTRAINT commerce_stock_reservation_events_kind_check"
    )
    op.execute(
        "ALTER TABLE commerce_stock_reservation_events ADD CONSTRAINT commerce_stock_reservation_events_kind_check CHECK(kind IN ('created','released','expired','consumed'))"
    )
    op.execute("""CREATE OR REPLACE FUNCTION guard_stock_reservation() RETURNS trigger AS $$ BEGIN
      IF (to_jsonb(NEW)-'state') IS DISTINCT FROM (to_jsonb(OLD)-'state') OR
        (NEW.state<>OLD.state AND NOT (OLD.state='active' AND NEW.state IN ('released','expired','consumed'))) THEN RAISE EXCEPTION 'Invalid stock reservation mutation'; END IF; RETURN NEW; END; $$ LANGUAGE plpgsql""")
    order_guard(True)


def downgrade():
    op.execute("""DO $$ BEGIN IF EXISTS(SELECT 1 FROM commerce_payment_attempts) OR EXISTS(SELECT 1 FROM commerce_order_agreements) OR
      EXISTS(SELECT 1 FROM commerce_stock_allocations) OR EXISTS(SELECT 1 FROM commerce_stock_reservations WHERE state='consumed') OR
      EXISTS(SELECT 1 FROM commerce_checkout_orders WHERE status NOT IN ('unpaid','cancelled','expired')) THEN RAISE EXCEPTION 'Export and reconcile payment coordination before downgrade'; END IF; END $$""")
    order_guard(False)
    op.execute(
        "ALTER TABLE commerce_stock_reservation_events DROP CONSTRAINT commerce_stock_reservation_events_kind_check"
    )
    op.execute(
        "ALTER TABLE commerce_stock_reservation_events ADD CONSTRAINT commerce_stock_reservation_events_kind_check CHECK(kind IN ('created','released','expired'))"
    )
    op.execute(
        "ALTER TABLE commerce_stock_reservations DROP CONSTRAINT commerce_stock_reservations_state_check"
    )
    op.execute(
        "ALTER TABLE commerce_stock_reservations ADD CONSTRAINT commerce_stock_reservations_state_check CHECK(state IN ('active','released','expired'))"
    )
    op.execute("""CREATE OR REPLACE FUNCTION guard_stock_reservation() RETURNS trigger AS $$ BEGIN
      IF (to_jsonb(NEW)-'state') IS DISTINCT FROM (to_jsonb(OLD)-'state') OR
        (NEW.state<>OLD.state AND NOT (OLD.state='active' AND NEW.state IN ('released','expired'))) THEN RAISE EXCEPTION 'Invalid stock reservation mutation'; END IF; RETURN NEW; END; $$ LANGUAGE plpgsql""")
    for table in [
        "commerce_payment_recoveries",
        "commerce_stock_allocations",
        "commerce_payment_receipts",
        "commerce_payment_attempts",
        "commerce_order_agreements",
    ]:
        op.drop_table(table)
    for function in [
        "guard_payment_recovery",
        "guard_payment_audit",
        "guard_payment_attempt",
    ]:
        op.execute("DROP FUNCTION " + function + "()")
