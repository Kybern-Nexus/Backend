"""Seed default fulfilment and shipping settings for existing stores."""

import json
from types import SimpleNamespace

from alembic import op
import sqlalchemy as sa

revision = "m03a20261213"
down_revision = "m02a20261212"
branch_labels = depends_on = None


def upgrade():
    from api.modules.commerce import fulfilment
    from api.modules.shipping import packing

    conn = op.get_bind()
    rows = conn.execute(
        sa.text(
            """
            SELECT s.id, s.store_name, s.location, s.address, s.business_hours, s.owner_id,
                   u.phone AS owner_phone
            FROM stores s
            LEFT JOIN users u ON u.id = s.owner_id
            WHERE s.deleted_at IS NULL
            """
        )
    ).mappings().all()

    for row in rows:
        store = SimpleNamespace(
            id=row["id"],
            store_name=row["store_name"],
            location=row["location"],
            address=row["address"],
            business_hours=row["business_hours"],
            owner_id=row["owner_id"],
        )
        fulfilment_cfg = fulfilment.store_defaults(store)

        # Build shipping default without ORM mapper initialization
        fake_db = SimpleNamespace(
            get=lambda _model, _uid, phone=row["owner_phone"]: SimpleNamespace(phone=phone)
        )
        shipping_cfg = packing.default_shipping_config(fake_db, store)

        conn.execute(
            sa.text(
                """
                INSERT INTO store_fulfilment_settings (store_id, revision, config)
                VALUES (:store_id, 0, CAST(:config AS jsonb))
                ON CONFLICT (store_id) DO NOTHING
                """
            ),
            {"store_id": row["id"], "config": json.dumps(fulfilment_cfg)},
        )
        conn.execute(
            sa.text(
                """
                INSERT INTO store_shipping_settings (store_id, revision, config)
                VALUES (:store_id, 0, CAST(:config AS jsonb))
                ON CONFLICT (store_id) DO NOTHING
                """
            ),
            {"store_id": row["id"], "config": json.dumps(shipping_cfg)},
        )


def downgrade():
    pass
