"""Persist unique stable storefront slugs, including collision-safe backfill."""

from alembic import op

revision = "d02s20261205"
down_revision = "c02d20261205"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE stores ADD COLUMN slug VARCHAR(128)")
    op.execute("CREATE UNIQUE INDEX uq_stores_slug ON stores(slug)")
    op.execute("""CREATE FUNCTION assign_store_slug() RETURNS trigger AS $$
    DECLARE base TEXT; candidate TEXT; suffix INTEGER := 1;
    BEGIN
        IF NEW.slug IS NOT NULL THEN RETURN NEW; END IF;
        -- Only store creation/backfill takes this short allocation mutex.
        PERFORM pg_advisory_xact_lock(723840925);
        base := trim(both '-' from regexp_replace(lower(NEW.store_name), '[^a-z0-9]+', '-', 'g'));
        IF base = '' THEN base := 'store'; END IF;
        IF base ~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' THEN
            base := 'store-' || base;
        END IF;
        candidate := base;
        WHILE EXISTS (SELECT 1 FROM stores WHERE slug = candidate) LOOP
            suffix := suffix + 1;
            candidate := base || '-' || suffix::text;
        END LOOP;
        NEW.slug := candidate;
        RETURN NEW;
    END; $$ LANGUAGE plpgsql""")
    op.execute(
        "CREATE TRIGGER assign_store_slug BEFORE INSERT OR UPDATE OF slug ON stores FOR EACH ROW EXECUTE FUNCTION assign_store_slug()"
    )
    op.execute("""DO $$ DECLARE item RECORD; BEGIN
        FOR item IN SELECT id FROM stores ORDER BY created_at, id LOOP
            UPDATE stores SET slug = NULL WHERE id = item.id;
        END LOOP;
    END $$""")
    op.execute("ALTER TABLE stores ALTER COLUMN slug SET NOT NULL")
    op.execute(
        "ALTER TABLE stores ADD CONSTRAINT ck_stores_slug CHECK(slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$')"
    )


def downgrade():
    op.execute("""DO $$ BEGIN IF EXISTS (SELECT 1 FROM stores) THEN
        RAISE EXCEPTION 'Preserve storefront URL mappings before slug downgrade';
    END IF; END $$""")
    op.execute("DROP TRIGGER assign_store_slug ON stores")
    op.execute("DROP FUNCTION assign_store_slug()")
    op.execute("ALTER TABLE stores DROP CONSTRAINT ck_stores_slug")
    op.execute("DROP INDEX uq_stores_slug")
    op.drop_column("stores", "slug")
