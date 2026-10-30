"""Bound automated recovery without preventing final verified bank settlement."""

from alembic import op

revision = "t05f20261029f"
down_revision = "t05e20261029e"
branch_labels = depends_on = None


def upgrade():
    op.execute(
        "ALTER TABLE commerce_refund_operations DROP CONSTRAINT commerce_refund_operations_review_generation_check"
    )
    op.execute(
        "ALTER TABLE commerce_refund_operations ADD CONSTRAINT ck_refund_review_generation CHECK(review_generation>=0)"
    )
    op.execute(
        "CREATE OR REPLACE FUNCTION guard_refund_review() RETURNS trigger AS $$ DECLARE r RECORD; BEGIN\n SELECT * INTO r FROM commerce_refund_operations WHERE id=NEW.operation_id;\n PERFORM 1 FROM commerce_checkout_orders WHERE id=r.order_id FOR UPDATE;\n IF NOT FOUND OR NEW.provider<>r.provider OR NEW.from_state<>r.state OR NEW.generation<>r.review_generation+1 OR r.submitted_at IS NULL OR NEW.observed_at<r.submitted_at OR NEW.evidence->>'reference' IS DISTINCT FROM r.reference OR (NEW.evidence->>'amount_minor')::bigint IS DISTINCT FROM r.amount_minor OR (NEW.action='close_unpaid' AND (r.bank_paid_at IS NOT NULL OR NEW.evidence->>'no_credit_final' IS DISTINCT FROM 'true')) THEN RAISE EXCEPTION 'Refund review must bind original submitted operation'; END IF;\n RETURN NEW; END; $$ LANGUAGE plpgsql"
    )


def downgrade():
    op.execute(
        "DO $$ BEGIN IF EXISTS(SELECT 1 FROM commerce_refund_reviews WHERE generation>3) THEN RAISE EXCEPTION 'Retain final bank evidence after bounded recovery'; END IF; END $$"
    )
    op.execute(
        "ALTER TABLE commerce_refund_operations DROP CONSTRAINT ck_refund_review_generation"
    )
    op.execute(
        "ALTER TABLE commerce_refund_operations ADD CONSTRAINT commerce_refund_operations_review_generation_check CHECK(review_generation>=0 AND review_generation<=3)"
    )
    op.execute(
        "CREATE OR REPLACE FUNCTION guard_refund_review() RETURNS trigger AS $$ DECLARE r RECORD; BEGIN\n SELECT * INTO r FROM commerce_refund_operations WHERE id=NEW.operation_id;\n PERFORM 1 FROM commerce_checkout_orders WHERE id=r.order_id FOR UPDATE;\n IF NOT FOUND OR NEW.provider<>r.provider OR NEW.from_state<>r.state OR NEW.generation<>r.review_generation+1 OR NEW.generation>3 OR r.submitted_at IS NULL OR NEW.observed_at<r.submitted_at OR NEW.evidence->>'reference' IS DISTINCT FROM r.reference OR (NEW.evidence->>'amount_minor')::bigint IS DISTINCT FROM r.amount_minor OR (NEW.action='close_unpaid' AND (r.bank_paid_at IS NOT NULL OR NEW.evidence->>'no_credit_final' IS DISTINCT FROM 'true')) THEN RAISE EXCEPTION 'Refund review must bind original submitted operation'; END IF;\n RETURN NEW; END; $$ LANGUAGE plpgsql"
    )
