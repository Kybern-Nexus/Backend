"""Owner-only first-release store lifecycle, guarded by a database uniqueness index."""

from uuid import UUID
import re

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from api.v1.app.store.models.store_model import Store
from api.v1.app.user.models.user_model import User
from api.v1.app.enums.enums import RoleType, StoreStatus
from api.infrastructure.identity.sessions import utcnow
from api.modules.discovery.locations import inferred_state


def slugify_store_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (name or "").lower().strip()).strip("-")


def public_store(store, db):
    from api.modules.media.service import trusted_logo

    return {
        key: getattr(store, key)
        for key in (
            "id",
            "store_name",
            "description",
            "location",
            "store_status",
            "business_hours",
            "merchant_presence",
            "verification_state",
            "discovery_state",
            "latitude",
            "longitude",
        )
    } | {
        "logo_url": trusted_logo(db, store),
        "slug": store.slug,
        "hours_timezone": "Africa/Lagos",
        "accepting_orders": store.accepting_orders
        and store.store_status == StoreStatus.ACTIVE,
    }


class StoreManager:
    def __init__(self, current_user):
        self.current_user = current_user
        if current_user.role != RoleType.MERCHANT:
            raise HTTPException(403, "Merchant access required")

    def owned(self, db, store_id=None):
        query = select(Store).where(
            Store.owner_id == self.current_user.id, Store.deleted_at.is_(None)
        )
        if store_id:
            try:
                ident = UUID(str(store_id))
            except ValueError:
                raise HTTPException(404, "Store not found") from None
            query = query.where(Store.id == ident)
        row = db.execute(query.with_for_update()).scalar_one_or_none()
        if not row:
            raise HTTPException(404, "Store not found")
        return row

    def create_store(self, data, db):
        owner = db.execute(
            select(User)
            .where(User.id == self.current_user.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).scalar_one()
        if not owner.is_active or owner.deleted_at or owner.role != RoleType.MERCHANT:
            raise HTTPException(403, "Merchant access required")
        if db.execute(
            select(Store.id).where(
                Store.owner_id == owner.id, Store.deleted_at.is_(None)
            )
        ).first():
            raise HTTPException(409, "You already have a store")
        values = data.model_dump(mode="json")
        values["address"] = values["location"]
        if "discovery_state" not in data.model_fields_set:
            values["discovery_state"] = inferred_state(values["location"])
        # Only merchant-provided pins may enter the coordinate fields. A state
        # or city label does not identify the store's exact location.
        store = Store(owner_id=owner.id, **values)
        db.add(store)
        try:
            db.flush()
            self._seed_default_fulfilment(db, store)
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(409, "Store name or owner already exists") from None
        db.refresh(store)
        return {
            "message": "Store created successfully",
            "data": public_store(store, db),
        }

    @staticmethod
    def _seed_default_fulfilment(db, store) -> None:
        from sqlalchemy.dialects.postgresql import insert as pg_insert
        from api.modules.commerce import fulfilment
        from api.modules.commerce.models import FulfilmentSettings
        from api.modules.shipping import packing
        from api.modules.shipping.models import ShippingStoreSettings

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

    def update_store(self, store_id, data, db):
        store = self.owned(db, store_id)
        if store.store_status == StoreStatus.SUSPENDED:
            raise HTTPException(403, "Suspended stores require platform review")
        for key, value in data.model_dump(mode="json", exclude_unset=True).items():
            if key == "logo_url":
                from api.modules.media import service as media
                from api.modules.media.models import MediaAsset

                if value is None:
                    store.logo_url = None
                else:
                    ident = media.logo_asset_id(value)
                    asset = db.get(MediaAsset, ident) if ident else None
                    if (
                        not asset
                        or asset.store_id != store.id
                        or asset.product_id is not None
                        or asset.state != "public"
                    ):
                        raise HTTPException(
                            422, "Upload a logo for this store before selecting it"
                        )
                    store.logo_url = media.public_path(asset.id)
                continue
            if value is not None or key in {"discovery_state", "latitude", "longitude"}:
                setattr(store, key, value)
                if key == "location":
                    store.address = value
        if (
            "location" in data.model_fields_set
            and "discovery_state" not in data.model_fields_set
            and store.discovery_state is None
        ):
            store.discovery_state = inferred_state(store.location)
        from api.modules.commerce.benefits import record_first_activation

        db.flush()
        record_first_activation(db, store)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(409, "Store name already exists") from None
        db.refresh(store)
        return {
            "message": "Store updated successfully",
            "data": public_store(store, db),
        }

    def get_store(self, db):
        return {
            "message": "Store fetched successfully",
            "data": public_store(self.owned(db), db),
        }

    def delete_store(self, store_id, db, reason=None):
        store = self.owned(db, store_id)
        if store.store_status == StoreStatus.SUSPENDED:
            raise HTTPException(403, "Suspended stores require platform review")
        store.deleted_at = utcnow()
        store.store_status = StoreStatus.INACTIVE
        store.delete_reason = reason
        db.commit()
        return {"message": "Store closed"}
