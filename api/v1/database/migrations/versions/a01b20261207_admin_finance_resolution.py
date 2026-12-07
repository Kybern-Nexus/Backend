"""Expand support_staff_grants permissions and allow audited FinanceCase hold resolution."""

from alembic import op

revision = "a01b20261207"
down_revision = "t02g20261206"
branch_labels = None
depends_on = None

ADMIN_PERMISSIONS_JSON = (
    '["cases.read","cases.decide","cases.review","cases.triage",'
    '"reviews.moderate","reviews.triage",'
    '"finance.reconcile","finance.read","finance.operate",'
    '"staff.read","staff.manage",'
    '"users.read","users.manage",'
    '"stores.read","stores.manage","benefits.manage",'
    '"catalog.read","catalog.manage",'
    '"orders.read","shipping.operate",'
    '"analytics.read","audit.read"]'
)

LEGACY_PERMISSIONS_JSON = (
    '["cases.read","cases.decide","cases.review","reviews.moderate","finance.reconcile"]'
)

UPGRADE_GUARD_FINANCE_CASE_SQL = """CREATE OR REPLACE FUNCTION guard_finance_case() RETURNS trigger AS $$ BEGIN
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

DOWNGRADE_GUARD_FINANCE_CASE_SQL = """CREATE OR REPLACE FUNCTION guard_finance_case() RETURNS trigger AS $$ BEGIN
      IF (to_jsonb(NEW)-ARRAY['state','revision','financial_hold']) IS DISTINCT FROM (to_jsonb(OLD)-ARRAY['state','revision','financial_hold'])
        OR (OLD.financial_hold AND NOT NEW.financial_hold) OR NEW.revision<OLD.revision OR NEW.revision>OLD.revision+1
        THEN RAISE EXCEPTION 'Invalid case mutation'; END IF;RETURN NEW;END;$$ LANGUAGE plpgsql"""


def upgrade():
    op.execute(
        """DO $$ DECLARE r RECORD; BEGIN
        FOR r IN (
            SELECT conname FROM pg_constraint
            WHERE conrelid = 'support_staff_grants'::regclass
              AND contype = 'c'
              AND pg_get_constraintdef(oid) LIKE '%permissions%'
        ) LOOP
            EXECUTE format('ALTER TABLE support_staff_grants DROP CONSTRAINT %I', r.conname);
        END LOOP;
        END $$"""
    )
    op.create_check_constraint(
        "ck_support_staff_permissions",
        "support_staff_grants",
        "jsonb_typeof(permissions)='array' AND jsonb_array_length(permissions) BETWEEN 1 AND 25 "
        f"AND permissions <@ '{ADMIN_PERMISSIONS_JSON}'::jsonb",
    )

    op.drop_constraint("ck_finance_case_state", "commerce_finance_cases", type_="check")
    op.create_check_constraint(
        "ck_finance_case_state",
        "commerce_finance_cases",
        "target_kind IN ('release','payout','settlement') "
        "AND state IN ('open','under_review','awaiting_provider','held','resolved') "
        "AND revision>=0",
    )
    op.execute(UPGRADE_GUARD_FINANCE_CASE_SQL)


def downgrade():
    op.execute(
        """DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM commerce_finance_cases WHERE state = 'resolved') THEN
            RAISE EXCEPTION 'Preserve resolved finance cases before downgrade';
        END IF;
        END $$"""
    )
    op.execute(DOWNGRADE_GUARD_FINANCE_CASE_SQL)
    op.drop_constraint("ck_finance_case_state", "commerce_finance_cases", type_="check")
    op.create_check_constraint(
        "ck_finance_case_state",
        "commerce_finance_cases",
        "target_kind IN ('release','payout','settlement') "
        "AND state IN ('open','under_review','awaiting_provider','held') "
        "AND revision>=0",
    )
    op.drop_constraint("ck_support_staff_permissions", "support_staff_grants", type_="check")
    op.create_check_constraint(
        "support_staff_grants_permissions_check",
        "support_staff_grants",
        "jsonb_typeof(permissions)='array' AND jsonb_array_length(permissions) BETWEEN 1 AND 5 "
        f"AND permissions <@ '{LEGACY_PERMISSIONS_JSON}'::jsonb",
    )
