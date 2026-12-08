"""Merge deployed staff-clear branch, retaining evidence-gated release recovery."""

from alembic import op

revision = "a01u20261208"
down_revision = ("a01t20261208", "a04b20261208")
branch_labels = depends_on = None


def upgrade():
    # Either branch may already be deployed. Install the final guard explicitly;
    # correctness must not depend on Alembic's ordering of the two parents.
    op.execute("""CREATE OR REPLACE FUNCTION guard_finance_case() RETURNS trigger AS $$ BEGIN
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


def downgrade():
    # Both parents remain after undoing a merge. Keep the stronger parent's
    # guard rather than reopening a manual financial-hold bypass.
    pass
