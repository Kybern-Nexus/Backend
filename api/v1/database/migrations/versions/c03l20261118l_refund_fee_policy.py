"""Immutable collected-commission evidence and exact voluntary-refund consent."""

from alembic import op

revision = "c03l20261118l"
down_revision = "c03k20261118k"
branch_labels = None
depends_on = None
DDL = [
    "\nCREATE TABLE commerce_commission_collections (\n\tid UUID NOT NULL, \n\titem_id UUID NOT NULL, \n\tprovider VARCHAR(60) NOT NULL, \n\treference VARCHAR(200) NOT NULL, \n\tfingerprint VARCHAR(64) NOT NULL, \n\tamount_minor BIGINT NOT NULL, \n\tcollected_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT uq_commission_collection_reference UNIQUE (provider, reference), \n\tCONSTRAINT ck_commission_collection_amount CHECK (amount_minor>0 AND amount_minor<=9007199254740991), \n\tFOREIGN KEY(item_id) REFERENCES commerce_ledger_items (id)\n)\n\n",
    "\nCREATE TABLE commerce_refund_fee_consents (\n\tid UUID NOT NULL, \n\torder_id UUID NOT NULL, \n\tbuyer_id UUID NOT NULL, \n\tsource_kind VARCHAR(24) NOT NULL, \n\tsource_id UUID NOT NULL, \n\tversion VARCHAR(36) NOT NULL, \n\tplan JSONB NOT NULL, \n\tconfirmed_at TIMESTAMP WITH TIME ZONE NOT NULL, \n\tPRIMARY KEY (id), \n\tCONSTRAINT uq_refund_fee_consent_version UNIQUE (order_id, source_kind, source_id, version), \n\tFOREIGN KEY(order_id) REFERENCES commerce_checkout_orders (id), \n\tFOREIGN KEY(buyer_id) REFERENCES users (id)\n)\n\n",
    "CREATE INDEX ix_commerce_commission_collections_item_id ON commerce_commission_collections (item_id)",
]


def upgrade():
    for sql in DDL:
        op.execute(sql)
    op.execute(
        "CREATE FUNCTION refund_fee_immutable() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'Refund fee evidence is immutable'; END $$"
    )
    for table in ("commerce_commission_collections", "commerce_refund_fee_consents"):
        op.execute(
            f"CREATE TRIGGER refund_fee_immutable BEFORE UPDATE ON {table} FOR EACH ROW EXECUTE FUNCTION refund_fee_immutable()"
        )


def downgrade():
    op.execute(
        "DO $$ BEGIN IF EXISTS(SELECT 1 FROM commerce_commission_collections) OR EXISTS(SELECT 1 FROM commerce_refund_fee_consents) THEN RAISE EXCEPTION 'Refund fee evidence requires explicit archival before downgrade'; END IF; END $$"
    )
    op.drop_table("commerce_refund_fee_consents")
    op.drop_table("commerce_commission_collections")
    op.execute("DROP FUNCTION refund_fee_immutable()")
