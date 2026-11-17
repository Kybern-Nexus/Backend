"""Owner-only first-release store lifecycle, guarded by a database uniqueness index."""

from uuid import UUID
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from api.v1.app.store.models.store_model import Store
from api.v1.app.user.models.user_model import User
from api.v1.app.enums.enums import RoleType, StoreStatus
from api.infrastructure.identity.sessions import utcnow


def public_store(store):
    return {
        key: getattr(store, key)
        for key in (
            "id",
            "store_name",
            "description",
            "logo_url",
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
        "hours_timezone": "Africa/Lagos",
        "accepting_orders": store.accepting_orders
        and store.store_status == StoreStatus.ACTIVE,
    }


def infer_state_and_coords(
    location_text: str | None,
) -> tuple[str | None, float | None, float | None]:
    if not location_text:
        return None, None, None
    text = location_text.lower()
    from api.modules.discovery.service import STATE_ALIASES, NIGERIAN_STATE_COORDINATES

    coord_map = {
        name.lower(): (lat, lon) for name, lat, lon in NIGERIAN_STATE_COORDINATES
    }
    for state_name, lat, lon in NIGERIAN_STATE_COORDINATES:
        if state_name.lower() in text:
            return state_name, lat, lon
    for state_key, aliases in STATE_ALIASES.items():
        if any(alias in text for alias in aliases):
            state_title = (
                state_key.upper() if state_key == "fct" else state_key.title()
            )
            coords = coord_map.get(state_key, (None, None))
            return state_title, coords[0], coords[1]
    return None, None, None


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
        if not values.get("discovery_state") and values.get("location"):
            inf_state, inf_lat, inf_lon = infer_state_and_coords(values["location"])
            if inf_state:
                values["discovery_state"] = inf_state
                if values.get("latitude") is None and inf_lat is not None:
                    values["latitude"] = inf_lat
                    values["longitude"] = inf_lon
        store = Store(owner_id=owner.id, **values)
        db.add(store)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(409, "Store name or owner already exists") from None
        db.refresh(store)
        return {"message": "Store created successfully", "data": public_store(store)}

    def update_store(self, store_id, data, db):
        store = self.owned(db, store_id)
        if store.store_status == StoreStatus.SUSPENDED:
            raise HTTPException(403, "Suspended stores require platform review")
        for key, value in data.model_dump(mode="json", exclude_unset=True).items():
            if value is not None:
                setattr(store, key, value)
                if key == "location":
                    store.address = value
        if not store.discovery_state and store.location:
            inf_state, inf_lat, inf_lon = infer_state_and_coords(store.location)
            if inf_state:
                store.discovery_state = inf_state
                if store.latitude is None and inf_lat is not None:
                    store.latitude = inf_lat
                    store.longitude = inf_lon
        from api.modules.commerce.benefits import record_first_activation

        db.flush()
        record_first_activation(db, store)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(409, "Store name already exists") from None
        db.refresh(store)
        return {"message": "Store updated successfully", "data": public_store(store)}

    def get_store(self, db):
        return {
            "message": "Store fetched successfully",
            "data": public_store(self.owned(db)),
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
