"""Scoped moderation and non-financial reconciliation assignments."""

from alembic import op

revision = "e04b20261105b"
down_revision = "e04a20261104a"
branch_labels = depends_on = None


def upgrade():
    op.execute("""CREATE TABLE support_work_items (
      id UUID PRIMARY KEY, reference VARCHAR(32) NOT NULL UNIQUE,
      review_id UUID UNIQUE REFERENCES purchase_reviews(id) ON DELETE CASCADE,
      finance_id UUID UNIQUE REFERENCES commerce_finance_cases(id) ON DELETE CASCADE,
      assigned_id UUID REFERENCES support_staff_grants(user_id) ON DELETE SET NULL,
      revision INTEGER NOT NULL DEFAULT 0 CHECK(revision>=0),created_at TIMESTAMPTZ NOT NULL,
      CHECK((review_id IS NULL)<>(finance_id IS NULL)))""")
    op.execute(
        "CREATE INDEX ix_support_work_assigned ON support_work_items(assigned_id,created_at)"
    )
    op.execute("""CREATE FUNCTION guard_support_work_target() RETURNS trigger AS $$ BEGIN
      IF NEW.id<>OLD.id OR NEW.reference<>OLD.reference OR NEW.review_id IS DISTINCT FROM OLD.review_id OR NEW.finance_id IS DISTINCT FROM OLD.finance_id OR NEW.created_at<>OLD.created_at THEN RAISE EXCEPTION 'Support work target is immutable'; END IF;
      RETURN NEW; END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER immutable_support_target BEFORE UPDATE ON support_work_items FOR EACH ROW EXECUTE FUNCTION guard_support_work_target()"
    )


def downgrade():
    op.execute(
        "DO $$ BEGIN IF EXISTS(SELECT 1 FROM support_work_items) THEN RAISE EXCEPTION 'Retain support work history before rollback'; END IF; END $$"
    )
    op.execute("DROP TABLE support_work_items")
    op.execute("DROP FUNCTION guard_support_work_target()")
