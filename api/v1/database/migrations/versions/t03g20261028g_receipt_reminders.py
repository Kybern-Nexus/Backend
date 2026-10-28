"""Durable receipt-review reminders; delivery is owned by notifications."""

from alembic import op

revision = "t03g20261028g"
down_revision = "t03f20261027f"
branch_labels = depends_on = None


def upgrade():
    op.execute("""CREATE TABLE commerce_receipt_reminders (
      id UUID PRIMARY KEY,order_id UUID NOT NULL REFERENCES commerce_checkout_orders(id) ON DELETE CASCADE,
      buyer_id UUID NOT NULL REFERENCES users(id),handover_id UUID NOT NULL REFERENCES commerce_fulfilment_lifecycle(id) ON DELETE CASCADE,
      stage INTEGER NOT NULL,due_at TIMESTAMPTZ NOT NULL,confirmation_due_at TIMESTAMPTZ NOT NULL,
      state VARCHAR(32) NOT NULL,reason VARCHAR(32),items JSONB NOT NULL,recorded_at TIMESTAMPTZ NOT NULL,
      CONSTRAINT uq_receipt_reminder_stage UNIQUE(handover_id,stage),
      CONSTRAINT ck_receipt_reminder_state CHECK(stage IN (24,48) AND state IN ('suppressed','awaiting_notifications')))""")
    op.execute(
        "CREATE INDEX ix_commerce_receipt_reminders_order_id ON commerce_receipt_reminders(order_id)"
    )
    op.execute(
        "CREATE TRIGGER immutable_receipt_reminder BEFORE UPDATE OR DELETE ON commerce_receipt_reminders FOR EACH ROW EXECUTE FUNCTION guard_payment_audit()"
    )
    op.execute("""CREATE FUNCTION guard_receipt_reminder() RETURNS trigger AS $$ BEGIN
      IF NOT EXISTS(SELECT 1 FROM commerce_checkout_orders o JOIN commerce_fulfilment_lifecycle h ON h.order_id=o.id
        WHERE o.id=NEW.order_id AND o.buyer_id=NEW.buyer_id AND h.id=NEW.handover_id AND h.kind='handover_verified'
        AND NEW.due_at=h.occurred_at+make_interval(hours=>NEW.stage)
        AND NEW.confirmation_due_at=h.occurred_at+interval '72 hours' AND NEW.recorded_at>=NEW.due_at)
        THEN RAISE EXCEPTION 'Reminder must match verified owned handover'; END IF; RETURN NEW; END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER scoped_receipt_reminder BEFORE INSERT ON commerce_receipt_reminders FOR EACH ROW EXECUTE FUNCTION guard_receipt_reminder()"
    )
    for kind, hours in [
        ("commerce.receipt.remind_first", 24),
        ("commerce.receipt.remind_final", 48),
    ]:
        op.execute(
            f"CREATE UNIQUE INDEX uq_{hours}h_receipt_reminder ON persisted_deadlines((refs->>'handover_id')) WHERE event_type='{kind}'"
        )
        op.execute(f"""INSERT INTO persisted_deadlines(id,event_id,event_type,refs,due_at,status,created_at)
          SELECT gen_random_uuid(),gen_random_uuid(),'{kind}',jsonb_build_object('order_id',order_id::text,'handover_id',id::text),
          occurred_at+interval '{hours} hours','pending',now() FROM commerce_fulfilment_lifecycle WHERE kind='handover_verified'""")


def downgrade():
    op.execute("""DO $$ BEGIN IF EXISTS(SELECT 1 FROM commerce_receipt_reminders) OR EXISTS(SELECT 1 FROM persisted_deadlines
      WHERE event_type IN ('commerce.receipt.remind_first','commerce.receipt.remind_final') AND status<>'pending')
      THEN RAISE EXCEPTION 'Retain processed receipt reminder history'; END IF; END $$""")
    op.execute(
        "DELETE FROM persisted_deadlines WHERE event_type IN ('commerce.receipt.remind_first','commerce.receipt.remind_final')"
    )
    op.execute("DROP INDEX uq_24h_receipt_reminder")
    op.execute("DROP INDEX uq_48h_receipt_reminder")
    op.drop_table("commerce_receipt_reminders")
    op.execute("DROP FUNCTION guard_receipt_reminder()")
