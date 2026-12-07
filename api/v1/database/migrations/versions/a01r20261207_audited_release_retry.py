"""Permit an audited, scoped lookup retry without resetting release history."""

from alembic import op

revision = "a01r20261207"
down_revision = "a01s20261207"
branch_labels = depends_on = None


def guard(allow_operator):
    exception = (
        """AND NOT (
      OLD.state='needs_review' AND NEW.state='pending' AND OLD.submitted_at IS NOT NULL
      AND NEW.attempts=OLD.attempts
      AND NOT EXISTS(SELECT 1 FROM commerce_finance_cases c JOIN commerce_checkout_orders o ON o.store_id=c.store_id
                     WHERE o.id=OLD.order_id AND c.financial_hold)
      AND EXISTS(SELECT 1 FROM admin_operator_commands a WHERE a.action='release_lookup_resumed'
                 AND a.target_id=OLD.id AND a.result->>'previous_state'=OLD.state
                 AND (a.result->>'previous_attempts')::integer=OLD.attempts))"""
        if allow_operator
        else ""
    )
    return """CREATE OR REPLACE FUNCTION guard_release_intent() RETURNS trigger AS $$ BEGIN
      IF TG_OP='INSERT' THEN
        IF NEW.state<>'prepared' OR NEW.submitted_at IS NOT NULL OR NEW.attempts<>0 OR NOT EXISTS(
          SELECT 1 FROM commerce_ledger_items i JOIN commerce_payment_attempts a ON a.id=i.attempt_id
          WHERE i.id=NEW.item_id AND i.order_id=NEW.order_id AND a.provider=NEW.provider
            AND NEW.cumulative_quantity<=i.quantity AND NEW.amount_minor<=i.seller_net_minor)
          THEN RAISE EXCEPTION 'Invalid prepared release'; END IF;
      ELSE
        IF (to_jsonb(NEW)-ARRAY['state','submitted_at','operation_id','lease_id','lease_until','recovery_id','attempts','reason'])
          IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['state','submitted_at','operation_id','lease_id','lease_until','recovery_id','attempts','reason'])
          OR NEW.attempts<OLD.attempts
          OR (OLD.submitted_at IS NOT NULL AND OLD.submitted_at IS DISTINCT FROM NEW.submitted_at)
          OR (OLD.operation_id IS NOT NULL AND OLD.operation_id IS DISTINCT FROM NEW.operation_id)
          OR (OLD.state IN ('approved','failed','cancelled','needs_review') AND NEW.state NOT IN (OLD.state,'needs_review') /* audited_operator_retry */)
          THEN RAISE EXCEPTION 'Invalid release intent mutation'; END IF;
      END IF; RETURN NEW; END; $$ LANGUAGE plpgsql""".replace(
        "/* audited_operator_retry */", exception
    )


def upgrade():
    op.execute(guard(True))


def downgrade():
    op.execute(guard(False))
