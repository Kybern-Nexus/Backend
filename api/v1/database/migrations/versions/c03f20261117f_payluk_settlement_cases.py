"""Assigned support may review settlement outcomes without financial finality."""
from alembic import op
revision = 'c03f20261117f'
down_revision = 'c03e20261117e'
branch_labels = depends_on = None


def constraint(kinds):
    op.create_check_constraint('ck_finance_case_state', 'commerce_finance_cases',
        f"target_kind IN ({kinds}) AND state IN ('open','under_review','awaiting_provider','held') AND revision>=0")


def upgrade():
    op.drop_constraint('ck_finance_case_state', 'commerce_finance_cases')
    constraint("'release','payout','settlement'")


def downgrade():
    op.execute("""DO $$ BEGIN IF EXISTS(SELECT 1 FROM commerce_finance_cases WHERE target_kind='settlement')
        THEN RAISE EXCEPTION 'Settlement review history must be retained'; END IF; END $$;""")
    op.drop_constraint('ck_finance_case_state', 'commerce_finance_cases')
    constraint("'release','payout'")
