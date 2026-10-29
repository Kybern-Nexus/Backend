"""Immutable price-only proposals and explicit buyer acceptance before wait expiry."""

from alembic import op

revision = "t04c20261028c"
down_revision = "t04b20261028b"
branch_labels = depends_on = None


def cancellation_guard(active):
    condition = "AND commerce_cancellation_active(request_id)" if active else ""
    acceptance = (
        "AND NOT EXISTS(SELECT 1 FROM commerce_retention_acceptances WHERE request_id=r.id)"
        if active
        else ""
    )
    op.execute(f"""CREATE OR REPLACE FUNCTION guard_cancellation_scope() RETURNS trigger AS $$
    DECLARE oid UUID; capacity NUMERIC; already NUMERIC;
    BEGIN
      IF TG_TABLE_NAME='commerce_cancellation_requests' THEN
        PERFORM 1 FROM commerce_checkout_orders o JOIN commerce_order_fulfilments f ON f.order_id=o.id
          WHERE o.id=NEW.order_id AND o.buyer_id=NEW.buyer_id AND o.status='paid'
          AND f.state<>'dispatched' AND NEW.requested_at>=f.paid_at
          AND NOT EXISTS(SELECT 1 FROM commerce_fulfilment_lifecycle h WHERE h.order_id=o.id AND h.kind IN ('handover_verified','cancel_requested'))
          FOR UPDATE OF o;
        IF NOT FOUND THEN RAISE EXCEPTION 'Cancellation requires owned paid order'; END IF;
      ELSIF TG_TABLE_NAME='commerce_cancellation_items' THEN
        SELECT r.order_id INTO oid FROM commerce_cancellation_requests r WHERE r.id=NEW.request_id;
        PERFORM 1 FROM commerce_checkout_orders WHERE id=oid FOR UPDATE;
        SELECT quantity INTO capacity FROM commerce_ledger_items WHERE id=NEW.item_id AND order_id=oid;
        SELECT COALESCE(SUM(quantity),0) INTO already FROM commerce_cancellation_items WHERE item_id=NEW.item_id {condition};
        IF capacity IS NULL OR NEW.quantity+already>capacity THEN RAISE EXCEPTION 'Cancellation quantity exceeds paid item scope'; END IF;
      ELSE
        PERFORM 1 FROM commerce_cancellation_requests r WHERE r.id=NEW.request_id AND r.mode='wait_for_seller'
          AND NEW.occurred_at>=r.requested_at AND (NEW.kind<>'wait_expired' OR NEW.occurred_at>=r.wait_until) {acceptance};
        IF NOT FOUND THEN RAISE EXCEPTION 'Cancellation decision must follow an undecided original wait'; END IF;
      END IF;
      RETURN NEW;
    END; $$ LANGUAGE plpgsql""")


def upgrade():
    op.execute("""CREATE TABLE commerce_retention_proposals (
      id UUID PRIMARY KEY,order_id UUID NOT NULL REFERENCES commerce_checkout_orders(id) ON DELETE CASCADE,
      request_id UUID NOT NULL REFERENCES commerce_cancellation_requests(id) ON DELETE CASCADE,
      seller_id UUID NOT NULL REFERENCES users(id),client_id UUID NOT NULL,fingerprint VARCHAR(64) NOT NULL,
      created_at TIMESTAMPTZ NOT NULL,expires_at TIMESTAMPTZ NOT NULL,terms JSONB NOT NULL,
      CONSTRAINT uq_retention_proposal_command UNIQUE(request_id,seller_id,client_id))""")
    op.execute(
        "CREATE INDEX ix_commerce_retention_proposals_order_id ON commerce_retention_proposals(order_id)"
    )
    op.execute(
        "CREATE INDEX ix_commerce_retention_proposals_request_id ON commerce_retention_proposals(request_id)"
    )
    op.execute("""CREATE TABLE commerce_retention_acceptances (
      id UUID PRIMARY KEY,request_id UUID NOT NULL UNIQUE REFERENCES commerce_cancellation_requests(id) ON DELETE CASCADE,
      proposal_id UUID NOT NULL UNIQUE REFERENCES commerce_retention_proposals(id) ON DELETE CASCADE,
      buyer_id UUID NOT NULL REFERENCES users(id),client_id UUID NOT NULL,fingerprint VARCHAR(64) NOT NULL,
      accepted_at TIMESTAMPTZ NOT NULL,terms JSONB NOT NULL)""")
    for table in ["commerce_retention_proposals", "commerce_retention_acceptances"]:
        op.execute(
            f"CREATE TRIGGER immutable_retention_audit BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION guard_payment_audit()"
        )
    op.execute("""CREATE FUNCTION guard_retention_scope() RETURNS trigger AS $$
    DECLARE r commerce_cancellation_requests%ROWTYPE; p commerce_retention_proposals%ROWTYPE; oid UUID;
    BEGIN
      SELECT * INTO r FROM commerce_cancellation_requests WHERE id=NEW.request_id;
      PERFORM 1 FROM commerce_checkout_orders WHERE id=r.order_id AND status='paid' FOR UPDATE;
      IF NOT FOUND OR r.mode<>'wait_for_seller' OR EXISTS(SELECT 1 FROM commerce_cancellation_decisions WHERE request_id=r.id)
        THEN RAISE EXCEPTION 'Revised terms require an undecided paid response wait'; END IF;
      IF TG_TABLE_NAME='commerce_retention_proposals' THEN
        IF NEW.order_id<>r.order_id OR NEW.created_at<r.requested_at OR NEW.created_at>=r.wait_until OR NEW.expires_at<>r.wait_until
          OR EXISTS(SELECT 1 FROM commerce_retention_acceptances WHERE request_id=r.id)
          OR NOT EXISTS(SELECT 1 FROM commerce_checkout_orders o JOIN stores s ON s.id=o.store_id WHERE o.id=r.order_id AND s.owner_id=NEW.seller_id)
          THEN RAISE EXCEPTION 'Proposal scope, seller or original wait mismatch'; END IF;
      ELSE
        SELECT * INTO p FROM commerce_retention_proposals WHERE id=NEW.proposal_id AND request_id=r.id;
        SELECT id INTO oid FROM commerce_retention_proposals WHERE request_id=r.id ORDER BY created_at DESC,id DESC LIMIT 1;
        IF p.id IS NULL OR NEW.buyer_id<>r.buyer_id OR NEW.accepted_at<p.created_at OR NEW.accepted_at>=r.wait_until
          OR NEW.proposal_id<>oid OR NEW.terms<>p.terms
          THEN RAISE EXCEPTION 'Acceptance requires buyer review of latest original-window terms'; END IF;
      END IF;
      RETURN NEW;
    END; $$ LANGUAGE plpgsql""")
    for table in ["commerce_retention_proposals", "commerce_retention_acceptances"]:
        op.execute(
            f"CREATE TRIGGER scoped_retention BEFORE INSERT ON {table} FOR EACH ROW EXECUTE FUNCTION guard_retention_scope()"
        )
    op.execute(
        "CREATE OR REPLACE FUNCTION commerce_cancellation_active(UUID) RETURNS BOOLEAN LANGUAGE SQL STABLE AS 'SELECT NOT EXISTS(SELECT 1 FROM commerce_retention_acceptances WHERE request_id=$1)'"
    )
    cancellation_guard(True)


def downgrade():
    op.execute("""DO $$ BEGIN IF EXISTS(SELECT 1 FROM commerce_retention_proposals) OR EXISTS(SELECT 1 FROM commerce_retention_acceptances)
      THEN RAISE EXCEPTION 'Retain explicit revised-deal agreement history'; END IF; END $$""")
    op.execute(
        "CREATE OR REPLACE FUNCTION commerce_cancellation_active(UUID) RETURNS BOOLEAN LANGUAGE SQL STABLE AS 'SELECT TRUE'"
    )
    cancellation_guard(False)
    op.drop_table("commerce_retention_acceptances")
    op.drop_table("commerce_retention_proposals")
    op.execute("DROP FUNCTION guard_retention_scope()")
