"""Durable catalog projection revisions and purpose-bound public images."""

from alembic import op

revision = "d03a742c81ef"
down_revision = "ca8d3476e5f9"
branch_labels = depends_on = None


def upgrade():
    op.execute("""CREATE TABLE catalog_search_state (
      product_id uuid PRIMARY KEY, store_id uuid NOT NULL,
      revision bigint NOT NULL DEFAULT 1, requested_revision bigint NOT NULL DEFAULT 0,
      indexed_revision bigint NOT NULL DEFAULT 0, lease_id uuid, lease_until timestamptz,
      next_attempt_at timestamptz NOT NULL DEFAULT now(), attempts integer NOT NULL DEFAULT 0,
      last_error varchar(64), changed_at timestamptz NOT NULL DEFAULT now())""")
    op.execute(
        "CREATE INDEX catalog_search_due ON catalog_search_state(next_attempt_at) WHERE indexed_revision < requested_revision"
    )
    op.execute("""CREATE TABLE catalog_search_generations (
      name varchar(160) PRIMARY KEY, state varchar(16) NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now())""")
    op.execute("""CREATE TABLE catalog_media_assets (
      id uuid PRIMARY KEY, store_id uuid NOT NULL REFERENCES stores(id),
      product_id uuid NOT NULL REFERENCES catalog_products(id) ON DELETE CASCADE,
      state varchar(16) NOT NULL, created_at timestamptz NOT NULL DEFAULT now())""")
    op.execute(
        "CREATE INDEX ix_catalog_media_assets_store_id ON catalog_media_assets(store_id)"
    )
    op.execute(
        "CREATE INDEX ix_catalog_media_assets_product_id ON catalog_media_assets(product_id)"
    )
    op.execute("""CREATE FUNCTION mark_catalog_projection(pid uuid, sid uuid) RETURNS void AS $$
    BEGIN
      IF pid IS NULL OR sid IS NULL THEN RETURN; END IF;
      INSERT INTO catalog_search_state(product_id,store_id) VALUES(pid,sid)
      ON CONFLICT(product_id) DO UPDATE SET revision=catalog_search_state.revision+1, changed_at=now();
      INSERT INTO outbox_events(id,event_type,refs,available_at)
      VALUES(gen_random_uuid(),'catalog.project',jsonb_build_object('product_id',pid),now());
    END; $$ LANGUAGE plpgsql""")
    op.execute("""CREATE FUNCTION catalog_projection_changed() RETURNS trigger AS $$
    DECLARE pid uuid; sid uuid; item record;
    BEGIN
      IF TG_TABLE_NAME = 'stores' THEN
        FOR item IN SELECT id FROM catalog_products WHERE store_id=NEW.id LOOP
          PERFORM mark_catalog_projection(item.id,NEW.id);
        END LOOP;
        RETURN NEW;
      ELSIF TG_TABLE_NAME = 'catalog_products' THEN
        IF TG_OP='DELETE' THEN pid=OLD.id; sid=OLD.store_id;
        ELSE pid=NEW.id; sid=NEW.store_id; END IF;
      ELSIF TG_TABLE_NAME = 'catalog_variants' THEN
        IF TG_OP='DELETE' THEN pid=OLD.product_id; ELSE pid=NEW.product_id; END IF;
      ELSE
        IF TG_OP='DELETE' THEN
          SELECT product_id INTO pid FROM catalog_variants WHERE id=OLD.variant_id;
        ELSE
          SELECT product_id INTO pid FROM catalog_variants WHERE id=NEW.variant_id;
        END IF;
      END IF;
      IF sid IS NULL THEN SELECT store_id INTO sid FROM catalog_products WHERE id=pid; END IF;
      PERFORM mark_catalog_projection(pid,sid);
      RETURN NULL;
    END; $$ LANGUAGE plpgsql""")
    for table in ("catalog_products", "catalog_variants", "catalog_units"):
        op.execute(
            f"CREATE TRIGGER projection_changed AFTER INSERT OR UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION catalog_projection_changed()"
        )
    op.execute(
        "CREATE TRIGGER projection_changed AFTER UPDATE ON stores FOR EACH ROW EXECUTE FUNCTION catalog_projection_changed()"
    )
    op.execute("SELECT mark_catalog_projection(id,store_id) FROM catalog_products")


def downgrade():
    for table in ("catalog_products", "catalog_variants", "catalog_units", "stores"):
        op.execute(f"DROP TRIGGER projection_changed ON {table}")
    op.execute("DROP FUNCTION catalog_projection_changed()")
    op.execute("DROP FUNCTION mark_catalog_projection(uuid,uuid)")
    op.execute("DROP TABLE catalog_media_assets")
    op.execute("DROP TABLE catalog_search_generations")
    op.execute("DROP TABLE catalog_search_state")
