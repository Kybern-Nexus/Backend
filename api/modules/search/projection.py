"""Explicit public projection; all reads occur in one repeatable-read snapshot."""

from .models import SearchState


def snapshot(factory, ident):
    from api.modules.catalog.models import CatalogProduct
    from api.modules.catalog.service import product_dict
    from api.v1.app.store.models.store_model import Store
    from api.v1.app.enums.enums import StoreStatus

    with factory() as db:
        db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
        state = db.get(SearchState, ident)
        if not state:
            return None
        revision = state.revision
        tombstone = {
            "id": str(ident),
            "store_id": str(state.store_id),
            "revision": revision,
            "visible": False,
        }
        product = db.get(CatalogProduct, ident)
        if not product or product.state != "published":
            return revision, tombstone
        store = db.get(Store, product.store_id)
        if not store or store.deleted_at or store.store_status != StoreStatus.ACTIVE:
            return revision, tombstone
        source = product_dict(db, product)
        variants = []
        for v in source["variants"]:
            variants.append(
                {
                    "id": v["id"],
                    "attributes": v["attributes"],
                    "asking_price_minor": v["asking_price_minor"],
                    "available": v["available"],
                    "units": [
                        {
                            k: u[k]
                            for k in (
                                "name",
                                "base_units_per_unit",
                                "minimum_quantity",
                                "increment",
                            )
                        }
                        for u in v["units"]
                    ],
                }
            )
        # No generic table/dict dump: private values never cross this boundary.
        doc = {
            k: source[k]
            for k in (
                "id",
                "name",
                "description",
                "category",
                "attributes",
                "currency",
                "negotiable",
            )
        }
        doc.update(
            store_id=str(store.id),
            store_name=store.store_name,
            store_location=store.location,
            asking_price_minor=min(
                (v["asking_price_minor"] for v in variants),
                default=source["asking_price_minor"],
            ),
            available=store.accepting_orders and any(v["available"] for v in variants),
            variants=variants,
            revision=revision,
            visible=True,
            image_url=None,
        )
        if product.image_url:
            from api.modules.media.service import trusted_image

            doc["image_url"] = trusted_image(db, product)
        return revision, doc


def request_projection(db, event):
    from sqlalchemy import update, func

    db.execute(
        update(SearchState)
        .where(SearchState.product_id == event.refs["product_id"])
        .values(
            requested_revision=func.greatest(
                SearchState.requested_revision, SearchState.revision
            )
        )
    )
