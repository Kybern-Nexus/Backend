"""Versioned merchant-declared delivery and physical pickup terms."""

from alembic import op

revision = "c01c609afe41e"
down_revision = "c01b598fec30d"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE store_fulfilment_settings (
        store_id UUID PRIMARY KEY REFERENCES stores(id) ON DELETE CASCADE,
        revision INTEGER NOT NULL DEFAULT 0 CONSTRAINT ck_fulfilment_revision CHECK(revision>=0),
        config JSONB NOT NULL CHECK(jsonb_typeof(config)='object')
    )""")


def downgrade():
    op.execute(
        "DO $$ BEGIN IF EXISTS(SELECT 1 FROM store_fulfilment_settings) THEN RAISE EXCEPTION 'Fulfilment settings exist; migrate them before downgrade'; END IF; END $$"
    )
    op.drop_table("store_fulfilment_settings")
