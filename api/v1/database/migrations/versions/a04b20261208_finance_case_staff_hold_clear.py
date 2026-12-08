"""Allow staff_actor_id in guard_finance_case when clearing financial_hold."""

from alembic import op

revision = "a04b20261208"
down_revision = "a03b20261207"
branch_labels = None
depends_on = None

UPGRADE_SQL = """CREATE OR REPLACE FUNCTION guard_finance_case() RETURNS trigger AS $$ BEGIN
      IF (to_jsonb(NEW)-ARRAY['state','revision','financial_hold']) IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['state','revision','financial_hold'])
        OR NEW.revision<OLD.revision OR NEW.revision>OLD.revision+1
        OR (
          OLD.financial_hold AND NOT NEW.financial_hold AND NOT (
            NEW.state = 'resolved'
            AND NEW.revision = OLD.revision + 1
            AND EXISTS (
              SELECT 1 FROM commerce_finance_case_events e
              WHERE e.case_id = NEW.id
                AND e.action = 'resolve'
                AND (e.actor_id IS NOT NULL OR e.staff_actor_id IS NOT NULL)
            )
          )
        )
        THEN RAISE EXCEPTION 'Invalid case mutation'; END IF;RETURN NEW;END;$$ LANGUAGE plpgsql"""

DOWNGRADE_SQL = """CREATE OR REPLACE FUNCTION guard_finance_case() RETURNS trigger AS $$ BEGIN
      IF (to_jsonb(NEW)-ARRAY['state','revision','financial_hold']) IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['state','revision','financial_hold'])
        OR NEW.revision<OLD.revision OR NEW.revision>OLD.revision+1
        OR (
          OLD.financial_hold AND NOT NEW.financial_hold AND NOT (
            NEW.state = 'resolved'
            AND NEW.revision = OLD.revision + 1
            AND EXISTS (
              SELECT 1 FROM commerce_finance_case_events e
              WHERE e.case_id = NEW.id AND e.action = 'resolve' AND e.actor_id IS NOT NULL
            )
          )
        )
        THEN RAISE EXCEPTION 'Invalid case mutation'; END IF;RETURN NEW;END;$$ LANGUAGE plpgsql"""


def upgrade():
    op.execute(UPGRADE_SQL)


def downgrade():
    op.execute(DOWNGRADE_SQL)
