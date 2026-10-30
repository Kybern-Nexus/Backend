"""Append-only staff moderation decisions, separately authorized by E-04."""

from alembic import op

revision = "e02c20261030c"
down_revision = "e02b20261030b"
branch_labels = depends_on = None


def upgrade():
    op.execute("""CREATE TABLE purchase_review_moderation (
      id UUID PRIMARY KEY,review_id UUID NOT NULL REFERENCES purchase_reviews(id) ON DELETE CASCADE,
      comment_id UUID REFERENCES purchase_review_comments(id) ON DELETE CASCADE,command_id UUID NOT NULL UNIQUE,
      staff_subject VARCHAR(128) NOT NULL CHECK(length(staff_subject)>0), evidence_ref VARCHAR(160) NOT NULL CHECK(length(evidence_ref)>0),
      sequence INTEGER NOT NULL,action VARCHAR(8) NOT NULL,reason VARCHAR(24) NOT NULL,created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
      CONSTRAINT uq_review_moderation_sequence UNIQUE(review_id,sequence),
      CONSTRAINT ck_review_moderation_action CHECK(action IN ('hide','restore') AND reason IN ('personal_information','spam','threats','abuse') AND sequence>0))""")
    op.execute(
        "CREATE TRIGGER guarded_review_history BEFORE INSERT OR UPDATE OR DELETE ON purchase_review_moderation FOR EACH ROW EXECUTE FUNCTION guard_purchase_review()"
    )


def downgrade():
    op.execute(
        "DO $$ BEGIN IF EXISTS(SELECT 1 FROM purchase_review_moderation) THEN RAISE EXCEPTION 'Retain moderation audit before rollback'; END IF; END $$"
    )
    op.execute("DROP TABLE purchase_review_moderation")
