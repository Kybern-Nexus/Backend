"""Immutable buyer photo follow-ups; originals remain unchanged."""

from alembic import op

revision = "e02d20261030d"
down_revision = "e02c20261030c"
branch_labels = depends_on = None


def upgrade():
    op.execute("""CREATE TABLE purchase_review_photos (
      id UUID PRIMARY KEY,review_id UUID NOT NULL REFERENCES purchase_reviews(id) ON DELETE CASCADE,
      comment_id UUID NOT NULL UNIQUE REFERENCES purchase_review_comments(id) ON DELETE CASCADE,
      source_sha256 VARCHAR(64) NOT NULL CHECK(source_sha256 ~ '^[0-9a-f]{64}$'), created_at TIMESTAMPTZ NOT NULL DEFAULT now())""")
    op.execute("""CREATE FUNCTION guard_review_photo() RETURNS trigger AS $$ BEGIN
      IF TG_OP='INSERT' THEN
        PERFORM 1 FROM purchase_reviews WHERE id=NEW.review_id FOR UPDATE;
        PERFORM 1 FROM purchase_reviews r JOIN purchase_review_comments c ON c.review_id=r.id
          WHERE r.id=NEW.review_id AND c.id=NEW.comment_id AND c.actor_id=r.buyer_id AND c.role='buyer';
        IF NOT FOUND THEN RAISE EXCEPTION 'Review photo requires reviewing buyer comment'; END IF;
        IF (SELECT count(*) FROM purchase_review_photos WHERE review_id=NEW.review_id)>=3 THEN RAISE EXCEPTION 'Review photo limit exceeded'; END IF;
        RETURN NEW;
      ELSIF TG_OP='DELETE' AND NOT EXISTS(SELECT 1 FROM purchase_reviews WHERE id=OLD.review_id) THEN RETURN OLD;
      END IF;
      RAISE EXCEPTION 'Review photo audit is immutable';
    END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER guarded_review_photo BEFORE INSERT OR UPDATE OR DELETE ON purchase_review_photos FOR EACH ROW EXECUTE FUNCTION guard_review_photo()"
    )


def downgrade():
    op.execute(
        "DO $$ BEGIN IF EXISTS(SELECT 1 FROM purchase_review_photos) THEN RAISE EXCEPTION 'Retain review photo history before rollback'; END IF; END $$"
    )
    op.execute("DROP TABLE purchase_review_photos")
    op.execute("DROP FUNCTION guard_review_photo()")
