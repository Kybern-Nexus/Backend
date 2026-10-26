"""Durable unpaid checkout submission and immutable terms, never funded orders."""

from alembic import op

revision = "c01g20261026g"
down_revision = "c01f20261026f"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE commerce_checkout_orders (
      id UUID PRIMARY KEY, buyer_id UUID NOT NULL REFERENCES users(id),
      store_id UUID NOT NULL REFERENCES stores(id),
      review_id UUID NOT NULL UNIQUE REFERENCES commerce_checkout_reviews(id),
      client_id UUID NOT NULL, reference VARCHAR(32) NOT NULL UNIQUE,
      status VARCHAR(20) NOT NULL DEFAULT 'unpaid',
      snapshot JSONB NOT NULL CHECK(jsonb_typeof(snapshot)='object'),
      financial_terms JSONB NOT NULL CHECK(jsonb_typeof(financial_terms)='object'),
      created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), expires_at TIMESTAMPTZ NOT NULL,
      CONSTRAINT uq_checkout_order_command UNIQUE(buyer_id,client_id),
      CONSTRAINT ck_checkout_order_status CHECK(status IN ('unpaid','cancelled','expired')),
      CONSTRAINT ck_checkout_order_expiry CHECK(expires_at>created_at))""")
    op.execute(
        "CREATE INDEX ix_checkout_orders_buyer_created ON commerce_checkout_orders(buyer_id,created_at,id)"
    )
    op.execute(
        "CREATE INDEX ix_checkout_orders_expiry ON commerce_checkout_orders(expires_at)"
    )
    op.execute("""CREATE FUNCTION guard_unpaid_checkout_order() RETURNS trigger AS $$ BEGIN
      IF (to_jsonb(NEW)-'status') IS DISTINCT FROM (to_jsonb(OLD)-'status') THEN
        RAISE EXCEPTION 'Checkout order terms are immutable';
      END IF;
      IF NEW.status<>OLD.status AND NOT
        (OLD.status='unpaid' AND NEW.status IN ('cancelled','expired')) THEN
        RAISE EXCEPTION 'Invalid unpaid order transition';
      END IF;
      RETURN NEW; END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER immutable_checkout_order BEFORE UPDATE ON commerce_checkout_orders FOR EACH ROW EXECUTE FUNCTION guard_unpaid_checkout_order()"
    )


def downgrade():
    op.execute("""DO $$ BEGIN IF EXISTS(SELECT 1 FROM commerce_checkout_orders)
      THEN RAISE EXCEPTION 'Export unpaid checkout orders before downgrade'; END IF; END $$""")
    op.drop_table("commerce_checkout_orders")
    op.execute("DROP FUNCTION guard_unpaid_checkout_order()")
