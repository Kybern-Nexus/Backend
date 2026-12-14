"""Enable default delivery/shipping on unconfigured revision-0 stores."""

import json
from types import SimpleNamespace

from alembic import op
import sqlalchemy as sa

revision = "m04a20261214"
down_revision = "m03a20261213"
branch_labels = depends_on = None


def upgrade():
    from api.modules.commerce import fulfilment
    from api.modules.shipping import packing

    conn = op.get_bind()
    rows = conn.execute(
        sa.text(
            """
            SELECT s.id, s.store_name, s.location, s.address, s.business_hours, s.owner_id,
                   u.phone AS owner_phone,
                   f.revision AS f_rev,
                   f.config->'delivery'->>'enabled' AS f_delivery,
                   f.config->'pickup'->>'enabled' AS f_pickup,
                   sh.revision AS sh_rev,
                   sh.config->'origin' AS sh_origin,
                   sh.config->'profiles' AS sh_profiles
            FROM stores s
            LEFT JOIN users u ON u.id = s.owner_id
            LEFT JOIN store_fulfilment_settings f ON f.store_id = s.id
            LEFT JOIN store_shipping_settings sh ON sh.store_id = s.id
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

        # Only touch stores that were never explicitly saved (revision 0 & both disabled)
        if row["f_rev"] is None or (
            row["f_rev"] == 0
            and row["f_delivery"] != "true"
            and row["f_pickup"] != "true"
        ):
            fulfilment_cfg = fulfilment.store_defaults(store)
            conn.execute(
                sa.text(
                    """
                    INSERT INTO store_fulfilment_settings (store_id, revision, config)
                    VALUES (:store_id, 0, CAST(:config AS jsonb))
                    ON CONFLICT (store_id) DO UPDATE
                    SET config = EXCLUDED.config
                    WHERE store_fulfilment_settings.revision = 0
                    """
                ),
                {"store_id": row["id"], "config": json.dumps(fulfilment_cfg)},
            )

        if row["sh_rev"] is None or (
            row["sh_rev"] == 0 and (not row["sh_profiles"] or row["sh_origin"] is None)
        ):
            fake_db = SimpleNamespace(
                get=lambda _model, _uid, phone=row["owner_phone"]: SimpleNamespace(
                    phone=phone
                )
            )
            shipping_cfg = packing.default_shipping_config(fake_db, store)
            conn.execute(
                sa.text(
                    """
                    INSERT INTO store_shipping_settings (store_id, revision, config)
                    VALUES (:store_id, 0, CAST(:config AS jsonb))
                    ON CONFLICT (store_id) DO UPDATE
                    SET config = EXCLUDED.config
                    WHERE store_shipping_settings.revision = 0
                    """
                ),
                {"store_id": row["id"], "config": json.dumps(shipping_cfg)},
            )


def downgrade():
    pass
