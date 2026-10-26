"""Versioned merchant promotion configuration, disabled unless explicitly set."""

from alembic import op

revision = "c01f20261026f"
down_revision = "c01e20261026e"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE store_promotion_settings (
      store_id UUID PRIMARY KEY REFERENCES stores(id) ON DELETE CASCADE,
      revision INTEGER NOT NULL DEFAULT 0 CHECK(revision>=0),
      config JSONB NOT NULL CHECK(jsonb_typeof(config)='object'))""")


def downgrade():
    op.execute("""DO $$ BEGIN IF EXISTS(SELECT 1 FROM store_promotion_settings)
      THEN RAISE EXCEPTION 'Export promotion settings before downgrade'; END IF; END $$""")
    op.drop_table("store_promotion_settings")
