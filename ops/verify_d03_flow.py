"""Synthetic smoke for the local development Compose stack only.

Run with: docker exec -i backend-api-1 venv/bin/python - < ops/verify_d03_flow.py
Creates and cleans only its own synthetic records; never use on a deployed system.
"""

from uuid import uuid4
from io import BytesIO
import time, shutil
import httpx
from PIL import Image
from sqlalchemy import select, delete, func
from main import app  # noqa: F401 - register all legacy ORM relationships
from api.v1.database.db import SessionLocal, engine
from api.v1.app.user.models.user_model import User
from api.v1.app.store.models.store_model import Store
from api.v1.app.enums.enums import RoleType
from api.modules.catalog import service, schemas
from api.modules.catalog.models import CatalogProduct, CatalogUnit
from api.modules.media import service as media
from api.modules.media.models import MediaAsset
from api.modules.search.models import SearchState
from api.infrastructure.jobs.models import OutboxEvent, InboxReceipt, WorkReplayAudit
from api.v1.utils.config import settings
from urllib.parse import urlsplit

assert settings.ENVIRONMENT == "development"
assert engine.url.database == "backend" and settings.DB_HOST == "postgres"
assert settings.MEDIA_DRIVER == "local"
assert urlsplit(settings.SEARCH_URL.get_secret_value()).hostname == "elasticsearch"
assert urlsplit(settings.BROKER_URL.get_secret_value()).hostname == "rabbitmq"
actor, store, asset = uuid4(), uuid4(), uuid4()
ident = None
try:
    with SessionLocal.begin() as db:
        user = User(
            id=actor,
            email=f"d03-smoke-{actor}@example.test",
            first_name="Synthetic",
            last_name="Smoke",
            role=RoleType.MERCHANT,
            email_verified=True,
        )
        db.add(user)
        db.flush()
        db.add(
            Store(
                id=store,
                owner_id=actor,
                store_name="Synthetic D03 store",
                location="Synthetic Lagos",
                address="Synthetic",
            )
        )
        db.flush()
        product = service.create_product(
            db,
            user,
            schemas.ProductCreate(
                name="Synthetic D03 rice",
                category="Synthetic",
                asking_price_minor=100000,
                private_minimum_minor=80000,
                negotiable=True,
            ),
        )
        ident = product.id
        variant = service.add_variant(
            db,
            user,
            ident,
            schemas.VariantCreate(
                sku="synthetic",
                units=[schemas.UnitCreate(name="item", base_units_per_unit="1")],
            ),
        )
        unit = db.scalar(
            select(CatalogUnit).where(CatalogUnit.variant_id == variant.id)
        )
        service.move_stock(
            db,
            user,
            variant.id,
            schemas.MovementCreate(
                command_id=uuid4(),
                unit_id=unit.id,
                kind="restock",
                quantity="10",
                reason="Synthetic D03 smoke",
            ),
        )
        stream = BytesIO()
        Image.new("RGB", (640, 480), "red").save(stream, format="PNG")
        media.put(asset, media.transform(stream.getvalue()))
        db.add(MediaAsset(id=asset, store_id=store, product_id=ident, state="public"))
        product.image_url = media.url(asset)
        product.state = "published"
        service.validate_publication(db, product)
    with httpx.Client(
        base_url="http://127.0.0.1:8000", timeout=5, trust_env=False
    ) as client:
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            response = client.get(
                "/api/v1/search/products",
                params={"store_id": str(store), "q": "Synthetic D03 rice"},
            )
            response.raise_for_status()
            if response.json()["items"]:
                break
            time.sleep(1)
        else:
            raise AssertionError("Real outbox/worker/indexer search did not converge")
        assert "private_minimum" not in response.text
        image = client.get(f"/api/v1/media/public/{asset}/768.webp")
        assert (
            image.status_code == 200 and image.headers["content-type"] == "image/webp"
        )
        print(
            "PASS: committed catalog -> outbox -> broker -> worker -> indexer -> public search; persistent nonroot media volume readable."
        )
        with SessionLocal.begin() as db:
            db.get(CatalogProduct, ident).state = "archived"
        assert (
            client.get(
                "/api/v1/search/products", params={"store_id": str(store)}
            ).json()["items"]
            == []
        )
        assert client.get(f"/api/v1/media/public/{asset}/768.webp").status_code == 404
        print(
            "PASS: unpublication hides stale search hits and denies new image reads immediately."
        )
finally:
    if ident:
        with SessionLocal.begin() as db:
            db.execute(delete(CatalogProduct).where(CatalogProduct.id == ident))
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            with SessionLocal() as db:
                state = db.get(SearchState, ident)
                outstanding = db.scalar(
                    select(func.count())
                    .select_from(OutboxEvent)
                    .where(
                        OutboxEvent.refs["product_id"].astext == str(ident),
                        OutboxEvent.status != "completed",
                    )
                )
                if (
                    not outstanding
                    and state
                    and state.indexed_revision >= state.revision
                ):
                    break
            time.sleep(1)
        with SessionLocal.begin() as db:
            events = select(OutboxEvent.id).where(
                OutboxEvent.event_type == "catalog.project",
                OutboxEvent.refs["product_id"].astext == str(ident),
            )
            db.execute(delete(InboxReceipt).where(InboxReceipt.event_id.in_(events)))
            db.execute(
                delete(WorkReplayAudit).where(WorkReplayAudit.event_id.in_(events))
            )
            db.execute(delete(OutboxEvent).where(OutboxEvent.id.in_(events)))
            db.execute(delete(SearchState).where(SearchState.product_id == ident))
            db.execute(delete(Store).where(Store.id == store))
            db.execute(delete(User).where(User.id == actor))
        shutil.rmtree(media.local_path(asset, 320).parent, ignore_errors=True)
        print("PASS: smoke-owned records/objects cleaned; unrelated data preserved.")
