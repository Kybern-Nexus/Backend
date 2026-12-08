"""Allow only evidence-linked reconciliation to clear a release review hold."""

from importlib import import_module
from alembic import op

revision = "a01t20261208"
down_revision = "a01r20261207"
branch_labels = depends_on = None

PROOF = """EXISTS(SELECT 1 FROM commerce_release_reconciliations x
  JOIN commerce_finance_cases c ON c.id=x.case_id
  WHERE c.target_kind='release' AND c.target_id=OLD.id AND x.case_revision=c.revision
    AND NEW.state IN ('approved','cancelled') AND NEW.attempts=OLD.attempts)"""


def upgrade():
    op.execute("""CREATE TABLE commerce_release_reconciliations (
      id UUID PRIMARY KEY,case_id UUID NOT NULL REFERENCES commerce_finance_cases(id) ON DELETE CASCADE,
      case_revision INTEGER NOT NULL,response_id UUID NOT NULL REFERENCES commerce_release_responses(id) ON DELETE CASCADE,
      release_id UUID NOT NULL REFERENCES commerce_item_releases(id) ON DELETE CASCADE,
      outcome VARCHAR(24) NOT NULL,recorded_at TIMESTAMPTZ NOT NULL,
      CONSTRAINT uq_release_reconciliation_revision UNIQUE(case_id,case_revision),
      CONSTRAINT ck_release_reconciliation CHECK(case_revision>=0 AND outcome IN ('booked','already_booked')));
      CREATE TRIGGER immutable_release_reconciliation BEFORE UPDATE OR DELETE ON commerce_release_reconciliations
      FOR EACH ROW EXECUTE FUNCTION guard_payment_audit();
      CREATE FUNCTION guard_release_reconciliation() RETURNS trigger AS $$ BEGIN
        IF NOT EXISTS(SELECT 1 FROM commerce_finance_cases c
          JOIN commerce_release_intents i ON c.target_kind='release' AND i.id=c.target_id
          JOIN commerce_release_responses r ON r.intent_id=i.id AND r.provider=i.provider
          JOIN commerce_item_releases b ON b.item_id=i.item_id AND b.provider=i.provider
          WHERE c.id=NEW.case_id AND c.financial_hold AND c.revision=NEW.case_revision
            AND r.id=NEW.response_id AND b.id=NEW.release_id AND NEW.recorded_at>=c.created_at
            AND r.facts->>'outcome'='approved' AND r.facts->>'reference'=i.reference
            AND r.facts->'approval'->>'item_id'=i.item_id::text
            AND r.facts->'approval'->>'coverage_version'=i.coverage_version::text
            AND r.facts->'approval'->>'operation_id'=b.operation_id
            AND (r.facts->'approval'->>'amount_minor')::bigint=i.amount_minor
            AND b.amount_minor=i.amount_minor AND b.cumulative_quantity=i.cumulative_quantity
            AND (r.facts->'approval'->>'cumulative_quantity')::numeric=i.cumulative_quantity)
          THEN RAISE EXCEPTION 'Release reconciliation requires matching booked provider evidence'; END IF;
        RETURN NEW; END; $$ LANGUAGE plpgsql;
      CREATE TRIGGER guarded_release_reconciliation BEFORE INSERT ON commerce_release_reconciliations
      FOR EACH ROW EXECUTE FUNCTION guard_release_reconciliation();
      CREATE OR REPLACE FUNCTION guard_finance_case() RETURNS trigger AS $$ BEGIN
        IF (to_jsonb(NEW)-ARRAY['state','revision','financial_hold']) IS DISTINCT FROM
           (to_jsonb(OLD)-ARRAY['state','revision','financial_hold'])
          OR (OLD.financial_hold AND NOT NEW.financial_hold AND NOT (
            NEW.state='resolved' AND NEW.revision=OLD.revision+1 AND OLD.target_kind='release'
            AND EXISTS(SELECT 1 FROM commerce_release_reconciliations x
                JOIN commerce_release_intents i ON i.id=OLD.target_id
                WHERE x.case_id=OLD.id AND x.case_revision=OLD.revision
                  AND i.state IN ('approved','cancelled'))))
          OR NEW.revision<OLD.revision OR NEW.revision>OLD.revision+1
          THEN RAISE EXCEPTION 'Invalid case mutation'; END IF;
        RETURN NEW; END; $$ LANGUAGE plpgsql;""")
    previous = import_module(
        "api.v1.database.migrations.versions.a01r20261207_audited_release_retry"
    )
    sql = previous.guard(True)
    sql = sql.replace("/* audited_operator_retry */", "")
    needle = "NEW.state NOT IN (OLD.state,'needs_review')"
    sql = sql.replace(needle, needle + " AND NOT (" + PROOF + ")")
    op.execute(sql)


def downgrade():
    op.execute("""DO $$ BEGIN IF EXISTS(SELECT 1 FROM commerce_release_reconciliations)
      THEN RAISE EXCEPTION 'Preserve release reconciliation evidence'; END IF; END $$""")
    op.execute(
        import_module(
            "api.v1.database.migrations.versions.a01r20261207_audited_release_retry"
        ).guard(True)
    )
    op.execute("""CREATE OR REPLACE FUNCTION guard_finance_case() RETURNS trigger AS $$ BEGIN
      IF (to_jsonb(NEW)-ARRAY['state','revision','financial_hold']) IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['state','revision','financial_hold'])
       OR (OLD.financial_hold AND NOT NEW.financial_hold) OR NEW.revision<OLD.revision OR NEW.revision>OLD.revision+1
       THEN RAISE EXCEPTION 'Invalid case mutation'; END IF; RETURN NEW; END; $$ LANGUAGE plpgsql;
      DROP TABLE commerce_release_reconciliations; DROP FUNCTION guard_release_reconciliation();""")
