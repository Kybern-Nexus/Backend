"""Verified purchase reviews, append-only participant comments and private reports."""

from alembic import op

revision = "e02b20261030b"
down_revision = "e02a20261030a"
branch_labels = depends_on = None


def upgrade():
    op.execute("""CREATE TABLE purchase_reviews (
      id UUID PRIMARY KEY, order_id UUID NOT NULL REFERENCES commerce_checkout_orders(id) ON DELETE CASCADE,
      buyer_id UUID NOT NULL REFERENCES users(id), store_id UUID NOT NULL REFERENCES stores(id),
      product_id UUID REFERENCES catalog_products(id), target_kind VARCHAR(8) NOT NULL, target_id UUID NOT NULL,
      rating INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5), body TEXT NOT NULL CHECK(length(body) BETWEEN 1 AND 2000),
      created_at TIMESTAMPTZ NOT NULL DEFAULT now(), CONSTRAINT uq_review_purchase_target UNIQUE(order_id,target_kind,target_id),
      CONSTRAINT ck_review_target CHECK((target_kind='store' AND product_id IS NULL AND target_id=store_id) OR (target_kind='product' AND product_id IS NOT NULL AND target_id=product_id)))""")
    op.execute(
        "CREATE INDEX ix_review_target ON purchase_reviews(target_kind,target_id,created_at)"
    )
    op.execute("""CREATE TABLE purchase_review_comments (
      id UUID PRIMARY KEY, review_id UUID NOT NULL REFERENCES purchase_reviews(id) ON DELETE CASCADE,
      actor_id UUID NOT NULL REFERENCES users(id), client_id UUID NOT NULL, role VARCHAR(12) NOT NULL CHECK(role IN ('buyer','merchant')),
      body TEXT NOT NULL CHECK(length(body) BETWEEN 1 AND 2000),created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
      CONSTRAINT uq_review_comment_command UNIQUE(actor_id,client_id))""")
    op.execute(
        "CREATE INDEX ix_purchase_review_comments_review_id ON purchase_review_comments(review_id)"
    )
    op.execute("""CREATE TABLE purchase_review_reports (
      id UUID PRIMARY KEY,review_id UUID NOT NULL REFERENCES purchase_reviews(id) ON DELETE CASCADE,
      actor_id UUID NOT NULL REFERENCES users(id),reason VARCHAR(24) NOT NULL CHECK(reason IN ('personal_information','abuse','spam','other')),
      created_at TIMESTAMPTZ NOT NULL DEFAULT now(),CONSTRAINT uq_review_report_actor UNIQUE(review_id,actor_id))""")
    op.execute("""CREATE FUNCTION guard_purchase_review() RETURNS trigger AS $$
    BEGIN
      IF TG_OP='INSERT' THEN
        IF TG_TABLE_NAME='purchase_reviews' THEN
          PERFORM 1 FROM commerce_checkout_orders o JOIN commerce_fulfilment_lifecycle h ON h.order_id=o.id AND h.kind='handover_verified'
            JOIN commerce_ledger_items i ON i.order_id=o.id
            WHERE o.id=NEW.order_id AND o.buyer_id=NEW.buyer_id AND o.store_id=NEW.store_id
            AND (NEW.target_kind='store' OR i.terms->'selection'->>'product_id'=NEW.product_id::text)
            AND (COALESCE((h.data->'item_quantities'->>i.id::text)::numeric,0)>0 OR
              (h.data->'item_quantities' IS NULL AND h.data->'item_ids' ? i.id::text));
          IF NOT FOUND THEN RAISE EXCEPTION 'Review requires verified purchase handover'; END IF;
        ELSIF TG_TABLE_NAME='purchase_review_comments' THEN
          PERFORM 1 FROM purchase_reviews r JOIN stores s ON s.id=r.store_id WHERE r.id=NEW.review_id
            AND ((NEW.role='buyer' AND NEW.actor_id=r.buyer_id) OR (NEW.role='merchant' AND NEW.actor_id=s.owner_id AND s.deleted_at IS NULL));
          IF NOT FOUND THEN RAISE EXCEPTION 'Review comments require a participant'; END IF;
        END IF;
        RETURN NEW;
      END IF;
      IF TG_OP='DELETE' THEN
        IF TG_TABLE_NAME='purchase_reviews' THEN
          IF NOT EXISTS(SELECT 1 FROM commerce_checkout_orders WHERE id=OLD.order_id) THEN RETURN OLD; END IF;
        ELSE
          IF NOT EXISTS(SELECT 1 FROM purchase_reviews WHERE id=OLD.review_id) THEN RETURN OLD; END IF;
        END IF;
      END IF;
      RAISE EXCEPTION 'Review history is immutable';
    END; $$ LANGUAGE plpgsql""")
    for table in [
        "purchase_reviews",
        "purchase_review_comments",
        "purchase_review_reports",
    ]:
        op.execute(
            f"CREATE TRIGGER guarded_review_history BEFORE INSERT OR UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION guard_purchase_review()"
        )


def downgrade():
    op.execute(
        "DO $$ BEGIN IF EXISTS(SELECT 1 FROM purchase_reviews) THEN RAISE EXCEPTION 'Retain review history before rollback'; END IF; END $$"
    )
    op.execute(
        "DROP TABLE purchase_review_reports, purchase_review_comments, purchase_reviews"
    )
    op.execute("DROP FUNCTION guard_purchase_review()")
