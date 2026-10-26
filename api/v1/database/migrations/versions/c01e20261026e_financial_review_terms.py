"""Private immutable financial-review estimates; no payment authority."""

from alembic import op

revision = "c01e20261026e"
down_revision = "c01d20261026d"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE commerce_checkout_financial_terms (
      review_id UUID PRIMARY KEY REFERENCES commerce_checkout_reviews(id) ON DELETE CASCADE,
      policy VARCHAR(60) NOT NULL, review_digest VARCHAR(64) NOT NULL,
      terms JSONB NOT NULL CHECK(jsonb_typeof(terms)='object'),
      created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )""")
    op.execute("""CREATE FUNCTION guard_checkout_financial_terms() RETURNS trigger AS $$
      BEGIN
        IF TG_OP='UPDATE' OR pg_trigger_depth()=1 THEN
          RAISE EXCEPTION 'Financial review terms are immutable; create a new review';
        END IF;
        RETURN OLD;
      END; $$ LANGUAGE plpgsql""")
    op.execute("""CREATE TRIGGER immutable_checkout_financial_terms BEFORE UPDATE OR DELETE
      ON commerce_checkout_financial_terms FOR EACH ROW EXECUTE FUNCTION guard_checkout_financial_terms()""")


def downgrade():
    op.execute("""DO $$ BEGIN IF EXISTS(SELECT 1 FROM commerce_checkout_financial_terms)
      THEN RAISE EXCEPTION 'Export financial review terms before downgrade'; END IF; END $$""")
    op.drop_table("commerce_checkout_financial_terms")
    op.execute("DROP FUNCTION guard_checkout_financial_terms()")
