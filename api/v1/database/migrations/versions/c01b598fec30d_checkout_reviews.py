"""Immutable one-store merchandise reviews, separate from orders and payment."""

from alembic import op

revision = "c01b598fec30d"
down_revision = "c01a487edb29c"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE commerce_checkout_reviews (
        id UUID PRIMARY KEY, buyer_id UUID NOT NULL REFERENCES users(id),
        store_id UUID NOT NULL REFERENCES stores(id), client_id UUID NOT NULL,
        request JSONB NOT NULL, snapshot JSONB NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(), expires_at TIMESTAMPTZ NOT NULL,
        CONSTRAINT uq_checkout_review_command UNIQUE(buyer_id,client_id),
        CONSTRAINT ck_checkout_review_expiry CHECK(expires_at>created_at)
    )""")
    op.execute(
        "CREATE INDEX ix_commerce_checkout_reviews_buyer_id ON commerce_checkout_reviews(buyer_id)"
    )
    op.execute("""CREATE FUNCTION guard_checkout_review() RETURNS trigger AS $$
        BEGIN RAISE EXCEPTION 'Checkout reviews are immutable'; END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER immutable_checkout_review BEFORE UPDATE ON commerce_checkout_reviews FOR EACH ROW EXECUTE FUNCTION guard_checkout_review()"
    )


def downgrade():
    op.execute(
        "DO $$ BEGIN IF EXISTS(SELECT 1 FROM commerce_checkout_reviews) THEN RAISE EXCEPTION 'Checkout review data exists; migrate it before downgrade'; END IF; END $$"
    )
    op.drop_table("commerce_checkout_reviews")
    op.execute("DROP FUNCTION guard_checkout_review()")
