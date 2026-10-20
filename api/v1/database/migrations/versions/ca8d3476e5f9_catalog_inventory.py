"""Exact catalog variants, selling units and stock history."""

from alembic import op

revision = "ca8d3476e5f9"
down_revision = "b97c2365d4f8"
branch_labels = depends_on = None


def upgrade():
    op.execute(
        "CREATE TABLE catalog_products (\n\tid UUID NOT NULL, \n\tstore_id UUID NOT NULL, \n\tname VARCHAR(150) NOT NULL, \n\tdescription TEXT NOT NULL, \n\tcategory VARCHAR(100) NOT NULL, \n\tattributes JSONB NOT NULL, \n\timage_url TEXT, \n\tcurrency VARCHAR(3) NOT NULL, \n\tquantity_kind VARCHAR(12) NOT NULL, \n\tbase_unit VARCHAR(40) NOT NULL, \n\tprice_basis_quantity NUMERIC(24, 6) NOT NULL, \n\tasking_price_minor BIGINT NOT NULL, \n\tprivate_minimum_minor BIGINT, \n\tnegotiable BOOLEAN NOT NULL, \n\tstate VARCHAR(16) NOT NULL, \n\tversion INTEGER NOT NULL, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tupdated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT ck_catalog_currency CHECK (currency = 'NGN'), \n\tCONSTRAINT ck_catalog_quantity_kind CHECK (quantity_kind IN ('count','measure')), \n\tCONSTRAINT ck_catalog_state CHECK (state IN ('draft','published','archived')), \n\tCONSTRAINT ck_catalog_positive_price CHECK (price_basis_quantity > 0 AND asking_price_minor > 0), \n\tCONSTRAINT ck_catalog_positive_minimum CHECK (private_minimum_minor IS NULL OR private_minimum_minor > 0), \n\tFOREIGN KEY(store_id) REFERENCES stores (id)\n)"
    )
    op.execute("CREATE INDEX ix_catalog_products_state ON catalog_products (state)")
    op.execute(
        "CREATE INDEX ix_catalog_products_store_id ON catalog_products (store_id)"
    )
    op.execute(
        "CREATE TABLE catalog_variants (\n\tid UUID NOT NULL, \n\tproduct_id UUID NOT NULL, \n\tsku VARCHAR(80) NOT NULL, \n\tattributes JSONB NOT NULL, \n\tasking_price_minor BIGINT, \n\tprivate_minimum_minor BIGINT, \n\tactive BOOLEAN NOT NULL, \n\ton_hand_base NUMERIC(24, 6) NOT NULL, \n\treserved_base NUMERIC(24, 6) NOT NULL, \n\tversion INTEGER NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT uq_catalog_variant_sku UNIQUE (product_id, sku), \n\tCONSTRAINT ck_catalog_stock_nonnegative CHECK (on_hand_base >= reserved_base AND reserved_base >= 0), \n\tCONSTRAINT ck_variant_positive_price CHECK (asking_price_minor IS NULL OR asking_price_minor > 0), \n\tCONSTRAINT ck_variant_positive_minimum CHECK (private_minimum_minor IS NULL OR private_minimum_minor > 0), \n\tFOREIGN KEY(product_id) REFERENCES catalog_products (id) ON DELETE CASCADE\n)"
    )
    op.execute(
        "CREATE INDEX ix_catalog_variants_product_id ON catalog_variants (product_id)"
    )
    op.execute(
        "CREATE TABLE catalog_units (\n\tid UUID NOT NULL, \n\tvariant_id UUID NOT NULL, \n\tname VARCHAR(40) NOT NULL, \n\tdescription VARCHAR(500) NOT NULL, \n\tbase_units_per_unit NUMERIC(24, 6) NOT NULL, \n\tminimum_quantity NUMERIC(24, 6) NOT NULL, \n\tincrement NUMERIC(24, 6) NOT NULL, \n\tactive BOOLEAN NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT uq_catalog_variant_unit UNIQUE (variant_id, name), \n\tCONSTRAINT ck_catalog_unit_positive CHECK (base_units_per_unit > 0 AND minimum_quantity > 0 AND increment > 0), \n\tFOREIGN KEY(variant_id) REFERENCES catalog_variants (id) ON DELETE CASCADE\n)"
    )
    op.execute("CREATE INDEX ix_catalog_units_variant_id ON catalog_units (variant_id)")
    op.execute(
        "CREATE TABLE catalog_stock_movements (\n\tid UUID NOT NULL, \n\tvariant_id UUID NOT NULL, \n\tunit_id UUID NOT NULL, \n\tactor_id UUID NOT NULL, \n\tcommand_id UUID NOT NULL, \n\tfingerprint VARCHAR(64) NOT NULL, \n\tkind VARCHAR(24) NOT NULL, \n\tquantity NUMERIC(24, 6) NOT NULL, \n\tdelta_base NUMERIC(24, 6) NOT NULL, \n\tbalance_after NUMERIC(24, 6) NOT NULL, \n\treason VARCHAR(500) NOT NULL, \n\texternal_total_minor BIGINT, \n\tcreated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT uq_catalog_stock_command UNIQUE (variant_id, command_id), \n\tCONSTRAINT ck_catalog_movement_kind CHECK (kind IN ('restock','external_sale','damage','correction')), \n\tCONSTRAINT ck_catalog_movement_delta CHECK (delta_base <> 0 AND balance_after >= 0), \n\tCONSTRAINT ck_catalog_external_amount CHECK (external_total_minor IS NULL OR (kind = 'external_sale' AND external_total_minor >= 0)), \n\tFOREIGN KEY(variant_id) REFERENCES catalog_variants (id) ON DELETE CASCADE, \n\tFOREIGN KEY(unit_id) REFERENCES catalog_units (id), \n\tFOREIGN KEY(actor_id) REFERENCES users (id)\n)"
    )
    op.execute(
        "CREATE INDEX ix_catalog_stock_movements_variant_id ON catalog_stock_movements (variant_id)"
    )
    op.execute("""CREATE FUNCTION guard_catalog_stock_history() RETURNS trigger AS $$
    BEGIN
      IF TG_OP = 'DELETE' AND NOT EXISTS (SELECT 1 FROM catalog_variants WHERE id = OLD.variant_id) THEN
        RETURN OLD;
      END IF;
      RAISE EXCEPTION 'Stock history is immutable; record a correction instead';
    END; $$ LANGUAGE plpgsql""")
    op.execute("""CREATE TRIGGER catalog_stock_history_immutable
      BEFORE UPDATE OR DELETE ON catalog_stock_movements
      FOR EACH ROW EXECUTE FUNCTION guard_catalog_stock_history()""")


def downgrade():
    op.execute(
        "DROP TRIGGER catalog_stock_history_immutable ON catalog_stock_movements"
    )
    op.execute("DROP FUNCTION guard_catalog_stock_history()")
    op.drop_table("catalog_stock_movements")
    op.drop_table("catalog_units")
    op.drop_table("catalog_variants")
    op.drop_table("catalog_products")
