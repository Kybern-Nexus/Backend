"""Versioned marketplace carts isolated from legacy unvalidated commerce data."""

from alembic import op

revision = "c01a487edb29c"
down_revision = "p02e376dca18b"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE commerce_carts (
        owner_id UUID PRIMARY KEY,
        revision INTEGER NOT NULL DEFAULT 0 CONSTRAINT ck_commerce_cart_revision CHECK(revision>=0),
        items JSONB NOT NULL DEFAULT '[]'::jsonb CHECK(jsonb_typeof(items)='array' AND jsonb_array_length(items)<=100)
    )""")


def downgrade():
    # Never silently erase durable purchase intent on a rollback.
    op.execute(
        "DO $$ BEGIN IF EXISTS(SELECT 1 FROM commerce_carts WHERE jsonb_array_length(items)>0) THEN RAISE EXCEPTION 'Cart data exists; migrate it before downgrade'; END IF; END $$"
    )
    op.drop_table("commerce_carts")
