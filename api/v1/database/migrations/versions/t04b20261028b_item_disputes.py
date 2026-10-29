"""Formal private item disputes and original-clock support escalation."""

from alembic import op

revision = "t04b20261028b"
down_revision = "t04a20261028a"
branch_labels = depends_on = None


def upgrade():
    op.execute(
        "CREATE FUNCTION commerce_cancellation_active(UUID) RETURNS BOOLEAN LANGUAGE SQL STABLE AS 'SELECT TRUE'"
    )
    op.execute("""CREATE TABLE commerce_item_disputes (
      id UUID PRIMARY KEY,order_id UUID NOT NULL REFERENCES commerce_checkout_orders(id) ON DELETE CASCADE,
      buyer_id UUID NOT NULL REFERENCES users(id),store_id UUID NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
      reference VARCHAR(32) NOT NULL UNIQUE,client_id UUID NOT NULL,fingerprint VARCHAR(64) NOT NULL,
      reason VARCHAR(24) NOT NULL,opened_at TIMESTAMPTZ NOT NULL,escalation_due_at TIMESTAMPTZ NOT NULL,
      financial_review_required BOOLEAN NOT NULL,
      CONSTRAINT uq_dispute_open_command UNIQUE(order_id,client_id),
      CONSTRAINT ck_dispute_reason CHECK(reason IN ('missing','incorrect','damaged','misrepresented')),
      CONSTRAINT ck_dispute_original_clock CHECK(escalation_due_at=opened_at+interval '48 hours'))""")
    op.execute(
        "CREATE INDEX ix_commerce_item_disputes_order_id ON commerce_item_disputes(order_id)"
    )
    op.execute(
        "CREATE INDEX ix_dispute_store_buyer ON commerce_item_disputes(store_id,buyer_id,opened_at)"
    )
    op.execute("""CREATE TABLE commerce_dispute_items (
      case_id UUID NOT NULL REFERENCES commerce_item_disputes(id) ON DELETE CASCADE,
      item_id UUID NOT NULL REFERENCES commerce_ledger_items(id) ON DELETE CASCADE,quantity NUMERIC(24,6) NOT NULL,
      required_hold_minor BIGINT NOT NULL,held_minor BIGINT NOT NULL,shortfall_minor BIGINT NOT NULL,
      PRIMARY KEY(case_id,item_id),CONSTRAINT ck_dispute_quantity CHECK(quantity>0 AND quantity<=1000000000000),
      CONSTRAINT ck_dispute_hold_conservation CHECK(held_minor>=0 AND shortfall_minor>=0
        AND required_hold_minor::numeric=held_minor::numeric+shortfall_minor::numeric AND required_hold_minor<=9007199254740991))""")
    op.execute("""CREATE TABLE commerce_dispute_entries (
      id UUID PRIMARY KEY,case_id UUID NOT NULL REFERENCES commerce_item_disputes(id) ON DELETE CASCADE,
      actor_id UUID REFERENCES users(id),client_id UUID NOT NULL,fingerprint VARCHAR(64) NOT NULL,
      sequence INTEGER NOT NULL,kind VARCHAR(24) NOT NULL,ciphertext TEXT,occurred_at TIMESTAMPTZ NOT NULL,
      CONSTRAINT uq_dispute_entry_command UNIQUE(case_id,client_id),
      CONSTRAINT uq_dispute_entry_sequence UNIQUE(case_id,sequence),
      CONSTRAINT ck_dispute_entry_kind CHECK(sequence>0 AND kind IN ('opened','statement','support_requested','auto_escalated')),
      CONSTRAINT ck_dispute_entry_actor CHECK((kind='auto_escalated' AND actor_id IS NULL) OR (kind<>'auto_escalated' AND actor_id IS NOT NULL)),
      CONSTRAINT ck_dispute_entry_private CHECK((kind IN ('opened','statement') AND ciphertext IS NOT NULL) OR (kind IN ('support_requested','auto_escalated') AND ciphertext IS NULL)))""")
    op.execute(
        "CREATE INDEX ix_commerce_dispute_entries_case_id ON commerce_dispute_entries(case_id)"
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_dispute_auto_escalation ON commerce_dispute_entries(case_id) WHERE kind='auto_escalated'"
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_dispute_deadline ON persisted_deadlines((refs->>'case_id')) WHERE event_type='commerce.dispute.escalate'"
    )
    for table in [
        "commerce_item_disputes",
        "commerce_dispute_items",
        "commerce_dispute_entries",
    ]:
        op.execute(
            f"CREATE TRIGGER immutable_dispute_audit BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION guard_payment_audit()"
        )
    op.execute("""CREATE FUNCTION guard_item_dispute() RETURNS trigger AS $$
    DECLARE oid UUID; capacity NUMERIC; total NUMERIC; d commerce_item_disputes%ROWTYPE;
    BEGIN
      IF TG_TABLE_NAME='commerce_item_disputes' THEN
        PERFORM 1 FROM commerce_checkout_orders o WHERE o.id=NEW.order_id AND o.buyer_id=NEW.buyer_id
          AND o.store_id=NEW.store_id AND o.status='paid' AND NEW.opened_at>=o.created_at FOR UPDATE;
        IF NOT FOUND THEN RAISE EXCEPTION 'Dispute requires owned paid scope'; END IF;
      ELSIF TG_TABLE_NAME IN ('commerce_dispute_items','commerce_cancellation_items') THEN
        IF TG_TABLE_NAME='commerce_dispute_items' THEN
          SELECT order_id INTO oid FROM commerce_item_disputes WHERE id=NEW.case_id;
        ELSE
          SELECT order_id INTO oid FROM commerce_cancellation_requests WHERE id=NEW.request_id;
        END IF;
        PERFORM 1 FROM commerce_checkout_orders WHERE id=oid FOR UPDATE;
        SELECT quantity INTO capacity FROM commerce_ledger_items WHERE id=NEW.item_id AND order_id=oid;
        SELECT COALESCE((SELECT SUM(quantity) FROM commerce_dispute_items WHERE item_id=NEW.item_id),0)
          + COALESCE((SELECT SUM(quantity) FROM commerce_cancellation_items WHERE item_id=NEW.item_id AND commerce_cancellation_active(request_id)),0) INTO total;
        IF capacity IS NULL OR total+NEW.quantity>capacity THEN RAISE EXCEPTION 'Affected quantity exceeds paid scope'; END IF;
      ELSE
        SELECT * INTO d FROM commerce_item_disputes WHERE id=NEW.case_id;
        PERFORM 1 FROM commerce_checkout_orders WHERE id=d.order_id FOR UPDATE;
        IF NEW.occurred_at<d.opened_at OR NEW.occurred_at<COALESCE((SELECT MAX(occurred_at) FROM commerce_dispute_entries WHERE case_id=d.id),d.opened_at)
          OR NEW.sequence<>COALESCE((SELECT MAX(sequence) FROM commerce_dispute_entries WHERE case_id=d.id),0)+1
          THEN RAISE EXCEPTION 'Dispute entry must follow original history'; END IF;
        IF NEW.kind='auto_escalated' THEN
          IF NEW.occurred_at<d.escalation_due_at THEN RAISE EXCEPTION 'Original escalation is not due'; END IF;
        ELSIF NEW.actor_id<>d.buyer_id AND NOT EXISTS(SELECT 1 FROM stores WHERE id=d.store_id AND owner_id=NEW.actor_id)
          THEN RAISE EXCEPTION 'Dispute entry requires a participant'; END IF;
      END IF;
      RETURN NEW;
    END; $$ LANGUAGE plpgsql""")
    for table in [
        "commerce_item_disputes",
        "commerce_dispute_items",
        "commerce_dispute_entries",
        "commerce_cancellation_items",
    ]:
        op.execute(
            f"CREATE TRIGGER scoped_item_dispute BEFORE INSERT ON {table} FOR EACH ROW EXECUTE FUNCTION guard_item_dispute()"
        )


def downgrade():
    op.execute("""DO $$ BEGIN IF EXISTS(SELECT 1 FROM commerce_item_disputes) OR EXISTS(
      SELECT 1 FROM persisted_deadlines WHERE event_type='commerce.dispute.escalate')
      THEN RAISE EXCEPTION 'Retain dispute and escalation audit history'; END IF; END $$""")
    op.execute("DROP TRIGGER scoped_item_dispute ON commerce_cancellation_items")
    for table in [
        "commerce_dispute_entries",
        "commerce_dispute_items",
        "commerce_item_disputes",
    ]:
        op.drop_table(table)
    op.execute("DROP INDEX uq_dispute_deadline")
    op.execute("DROP FUNCTION guard_item_dispute()")
    op.execute("DROP FUNCTION commerce_cancellation_active(UUID)")
