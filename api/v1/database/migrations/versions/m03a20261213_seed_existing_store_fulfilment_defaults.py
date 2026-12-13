"""Seed default fulfilment and shipping settings for existing stores."""

from alembic import op
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

revision = "m03a20261213"
down_revision = "m02a20261212"
branch_labels = depends_on = None


def upgrade():
    from api.modules.commerce import fulfilment
    from api.modules.commerce.models import FulfilmentSettings
    from api.modules.shipping import packing
    from api.modules.shipping.models import ShippingStoreSettings
    from api.v1.app.store.models.store_model import Store

    db = Session(bind=op.get_bind())
    try:
        stores = db.scalars(select(Store).where(Store.deleted_at.is_(None))).all()
        for store in stores:
            db.execute(
                pg_insert(FulfilmentSettings)
                .values(
                    store_id=store.id,
                    revision=0,
                    config=fulfilment.store_defaults(store),
                )
                .on_conflict_do_nothing()
            )
            db.execute(
                pg_insert(ShippingStoreSettings)
                .values(
                    store_id=store.id,
                    revision=0,
                    config=packing.default_shipping_config(db, store),
                )
                .on_conflict_do_nothing()
            )
        db.flush()
    finally:
        db.close()


def downgrade():
    pass
