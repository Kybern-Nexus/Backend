"""Separate courier-reported delivery from buyer-verified handover."""

from alembic import op

revision = "t02g20261206"
down_revision = "d02s20261205"
branch_labels = None
depends_on = None

BASE_KINDS = "'ready','notice','extension_proposed','extension_accepted','extension_declined','cancel_requested','code_issued','handover_verified'"


UPGRADE_RECEIPT_GUARD_SQL = """CREATE OR REPLACE FUNCTION guard_receipt_header() RETURNS trigger AS $$ BEGIN
      PERFORM 1 FROM commerce_checkout_orders WHERE id=NEW.order_id AND buyer_id=NEW.buyer_id FOR UPDATE;
      IF NOT FOUND OR NOT EXISTS(SELECT 1 FROM commerce_fulfilment_lifecycle h WHERE h.id=NEW.handover_id
        AND h.order_id=NEW.order_id AND h.kind IN ('handover_verified','carrier_delivered') AND h.occurred_at<=NEW.confirmed_at)
        OR EXISTS(SELECT 1 FROM commerce_receipt_confirmations r WHERE r.order_id=NEW.order_id AND r.confirmed_at>NEW.confirmed_at)
        THEN RAISE EXCEPTION 'Owned delivery evidence and monotonic receipt time required'; END IF;
      RETURN NEW; END; $$ LANGUAGE plpgsql"""

DOWNGRADE_RECEIPT_GUARD_SQL = """CREATE OR REPLACE FUNCTION guard_receipt_header() RETURNS trigger AS $$ BEGIN
      PERFORM 1 FROM commerce_checkout_orders WHERE id=NEW.order_id AND buyer_id=NEW.buyer_id FOR UPDATE;
      IF NOT FOUND OR NOT EXISTS(SELECT 1 FROM commerce_fulfilment_lifecycle h WHERE h.id=NEW.handover_id
        AND h.order_id=NEW.order_id AND h.kind IN ('handover_verified') AND h.occurred_at<=NEW.confirmed_at)
        OR EXISTS(SELECT 1 FROM commerce_receipt_confirmations r WHERE r.order_id=NEW.order_id AND r.confirmed_at>NEW.confirmed_at)
        THEN RAISE EXCEPTION 'Owned delivery evidence and monotonic receipt time required'; END IF;
      RETURN NEW; END; $$ LANGUAGE plpgsql"""


def review_guard(upgrade):
    old = "h.kind='handover_verified'"
    new = "h.kind IN ('handover_verified','carrier_delivered')"
    before, after = (old, new) if upgrade else (new, old)
    from sqlalchemy import text

    connection = op.get_bind()
    definition = connection.execute(
        text("SELECT pg_get_functiondef('guard_purchase_review()'::regprocedure)")
    ).scalar_one()
    if before not in definition:
        raise RuntimeError("Unexpected purchase review guard; review before migration")
    connection.execute(text(definition.replace(before, after)))


def upgrade():
    review_guard(True)
    op.execute(UPGRADE_RECEIPT_GUARD_SQL)
    op.execute(
        "ALTER TABLE commerce_fulfilment_lifecycle DROP CONSTRAINT IF EXISTS commerce_fulfilment_lifecycle_kind_check"
    )
    op.execute(
        "ALTER TABLE commerce_fulfilment_lifecycle DROP CONSTRAINT IF EXISTS ck_fulfilment_lifecycle_kind"
    )
    op.create_check_constraint(
        "ck_fulfilment_lifecycle_kind",
        "commerce_fulfilment_lifecycle",
        "kind IN (" + BASE_KINDS + ",'carrier_delivered')",
    )


def downgrade():
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM commerce_fulfilment_lifecycle WHERE kind='carrier_delivered') THEN
            RAISE EXCEPTION 'Preserve carrier delivery and linked buyer receipt evidence before downgrade';
        END IF;
    END $$""")
    op.execute(
        "ALTER TABLE commerce_fulfilment_lifecycle DROP CONSTRAINT IF EXISTS commerce_fulfilment_lifecycle_kind_check"
    )
    op.execute(
        "ALTER TABLE commerce_fulfilment_lifecycle DROP CONSTRAINT IF EXISTS ck_fulfilment_lifecycle_kind"
    )
    op.create_check_constraint(
        "ck_fulfilment_lifecycle_kind",
        "commerce_fulfilment_lifecycle",
        "kind IN (" + BASE_KINDS + ")",
    )
    op.execute(DOWNGRADE_RECEIPT_GUARD_SQL)
    review_guard(False)
