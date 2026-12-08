"""Recognize exact historical release-reference keys with fresh cash evidence."""

from alembic import op

revision = "a01v20261208"
down_revision = "a01u20261208"
branch_labels = depends_on = None


def guard(allow_legacy):
    legacy = (
        """OR (
      NEW.outcome='already_booked' AND i.provider='payluk'
      AND i.operation_id=b.operation_id
      AND b.operation_id='payluk:release:' || i.reference
      AND b.coverage_version=i.coverage_version
      AND r.facts->'approval'->>'operation_id' ~ '^payluk:credit:[0-9a-f]{24}$'
      AND EXISTS(SELECT 1 FROM commerce_ledger_items item
        JOIN payluk_order_bindings p ON p.attempt_id=item.attempt_id
        WHERE item.id=i.item_id AND b.event_id='payluk:release:' || p.escrow_id))"""
        if allow_legacy
        else ""
    )
    return """CREATE OR REPLACE FUNCTION guard_release_reconciliation() RETURNS trigger AS $$ BEGIN
      IF NOT EXISTS(SELECT 1 FROM commerce_finance_cases c
        JOIN commerce_release_intents i ON c.target_kind='release' AND i.id=c.target_id
        JOIN commerce_release_responses r ON r.intent_id=i.id AND r.provider=i.provider
        JOIN commerce_item_releases b ON b.item_id=i.item_id AND b.provider=i.provider
        WHERE c.id=NEW.case_id AND c.financial_hold AND c.revision=NEW.case_revision
          AND r.id=NEW.response_id AND b.id=NEW.release_id AND NEW.recorded_at>=c.created_at
          AND r.facts->>'outcome'='approved' AND r.facts->>'reference'=i.reference
          AND r.facts->'approval'->>'item_id'=i.item_id::text
          AND r.facts->'approval'->>'coverage_version'=i.coverage_version::text
          AND (r.facts->'approval'->>'operation_id'=b.operation_id /* legacy_binding */)
          AND (r.facts->'approval'->>'amount_minor')::bigint=i.amount_minor
          AND b.amount_minor=i.amount_minor AND b.cumulative_quantity=i.cumulative_quantity
          AND (r.facts->'approval'->>'cumulative_quantity')::numeric=i.cumulative_quantity)
        THEN RAISE EXCEPTION 'Release reconciliation requires matching booked provider evidence'; END IF;
      RETURN NEW; END; $$ LANGUAGE plpgsql;""".replace("/* legacy_binding */", legacy)


def upgrade():
    op.execute(guard(True))


def downgrade():
    op.execute(guard(False))
