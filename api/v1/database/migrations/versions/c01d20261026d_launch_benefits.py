"""Private waitlist provenance and one-time merchant activation, no guessed history."""

from alembic import op

revision = "c01d20261026d"
down_revision = "e01c20261025c"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE commerce_waitlist_entries (
      email_digest VARCHAR(64) PRIMARY KEY, joined_at TIMESTAMPTZ NOT NULL,
      source_ref VARCHAR(250) NOT NULL, claimed_by UUID UNIQUE
    )""")
    op.execute("""CREATE TABLE commerce_merchant_activations (
      merchant_id UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
      store_id UUID, activated_at TIMESTAMPTZ, historical_unknown BOOLEAN NOT NULL DEFAULT FALSE,
      waitlist_digest VARCHAR(64) REFERENCES commerce_waitlist_entries(email_digest),
      CONSTRAINT ck_merchant_activation_known CHECK (
        (historical_unknown AND activated_at IS NULL) OR
        (NOT historical_unknown AND activated_at IS NOT NULL))
    )""")
    # Existing stores can have unobserved earlier publication/opening history.
    op.execute("""INSERT INTO commerce_merchant_activations (merchant_id, historical_unknown)
      SELECT DISTINCT owner_id, TRUE FROM stores ON CONFLICT DO NOTHING""")


def downgrade():
    op.execute("""DO $$ BEGIN IF EXISTS(SELECT 1 FROM commerce_waitlist_entries)
      OR EXISTS(SELECT 1 FROM commerce_merchant_activations)
      THEN RAISE EXCEPTION 'Export benefit provenance and activation history before downgrade';
      END IF; END $$""")
    op.drop_table("commerce_merchant_activations")
    op.drop_table("commerce_waitlist_entries")
