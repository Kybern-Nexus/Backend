"""Explicit discovery preferences, bounded signals and optional merchant coordinates."""

from alembic import op

revision = "e01a710de231f"
down_revision = "c01c609afe41e"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""ALTER TABLE stores ADD COLUMN discovery_state VARCHAR(20),
        ADD COLUMN latitude DOUBLE PRECISION, ADD COLUMN longitude DOUBLE PRECISION,
        ADD CONSTRAINT ck_store_discovery_coordinates CHECK (
            (latitude IS NULL AND longitude IS NULL) OR
            (latitude IS NOT NULL AND longitude IS NOT NULL AND latitude BETWEEN -90 AND 90
             AND longitude BETWEEN -180 AND 180))""")
    op.execute("CREATE INDEX ix_store_discovery_state ON stores(discovery_state)")
    op.execute(
        "CREATE INDEX ix_store_discovery_coordinates ON stores(latitude,longitude)"
    )
    op.execute("CREATE INDEX ix_store_discovery_location ON stores(lower(location))")
    op.execute("""CREATE TABLE discovery_preferences (
        user_id UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
        revision INTEGER NOT NULL DEFAULT 0 CHECK(revision>=0),
        config JSONB NOT NULL DEFAULT '{}' CHECK(jsonb_typeof(config)='object'))""")
    op.execute("""CREATE TABLE discovery_signals (
        user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        product_id UUID NOT NULL REFERENCES catalog_products(id) ON DELETE CASCADE,
        kind VARCHAR(8) NOT NULL CHECK(kind IN ('view','like','save')),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        PRIMARY KEY(user_id,product_id,kind))""")
    op.execute(
        "CREATE INDEX ix_discovery_signal_user_time ON discovery_signals(user_id,updated_at)"
    )


def downgrade():
    op.execute("""DO $$ BEGIN IF EXISTS(SELECT 1 FROM discovery_preferences)
        OR EXISTS(SELECT 1 FROM discovery_signals)
        OR EXISTS(SELECT 1 FROM stores WHERE discovery_state IS NOT NULL OR latitude IS NOT NULL)
        THEN RAISE EXCEPTION 'Discovery preferences, signals or location facts exist; export them before downgrade';
        END IF; END $$""")
    op.drop_table("discovery_signals")
    op.drop_table("discovery_preferences")
    op.drop_index("ix_store_discovery_coordinates", table_name="stores")
    op.drop_index("ix_store_discovery_state", table_name="stores")
    op.drop_index("ix_store_discovery_location", table_name="stores")
    op.drop_constraint("ck_store_discovery_coordinates", "stores")
    op.drop_column("stores", "longitude")
    op.drop_column("stores", "latitude")
    op.drop_column("stores", "discovery_state")
