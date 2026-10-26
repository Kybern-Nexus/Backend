"""Disposable discovery migration roundtrip; populated preferences/location block rollback."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from uuid import uuid4
from verification.isolation import isolated_environment

os.environ.update(isolated_environment(os.environ))
name = "discovery_verify_" + uuid4().hex[:16]
os.environ["DB_NAME"] = name
from api.v1.utils.config import settings
from sqlalchemy import create_engine, text, inspect, select, delete
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from sqlalchemy.exc import DBAPIError
from alembic import command
from alembic.config import Config
from api.v1.database import registry  # noqa: F401
from api.modules.discovery.models import DiscoveryPreferences
from api.v1.app.user.models.user_model import User
from api.v1.app.store.models.store_model import Store
from api.modules.catalog.models import CatalogProduct, CatalogVariant
from api.modules.media.models import MediaAsset, ProductPhoto
from api.modules.pricepal.comparison_models import CatalogEquivalenceReview
from datetime import datetime, timezone, timedelta

url = make_url(settings.DATABASE_URL)
admin = create_engine(url.set(database="backend_verify"), isolation_level="AUTOCOMMIT")
scratch = create_engine(url)
with admin.connect() as conn:
    conn.execute(text(f'CREATE DATABASE "{name}"'))
try:
    cfg = Config("alembic.ini")
    command.upgrade(cfg, "e01c20261025c")
    with Session(scratch) as db, db.begin():
        user = User(
            first_name="Synthetic",
            last_name="Discovery migration",
            email="discovery-migration@example.invalid",
        )
        db.add(user)
        db.flush()
        user_id = user.id
        store = Store(
            owner_id=user.id,
            store_name="Synthetic discovery migration",
            location="Actual merchant location",
            address="Actual merchant location",
            discovery_state="Lagos",
            latitude=6.6,
            longitude=3.35,
        )
        db.add(store)
        db.add(
            DiscoveryPreferences(
                user_id=user.id, revision=1, config={"interests": ["Fashion"]}
            )
        )
    for reason in ("preferences", "coordinates"):
        try:
            command.downgrade(cfg, "c01c609afe41e")
        except DBAPIError:
            pass
        else:
            raise AssertionError(
                f"Populated discovery {reason} must block destructive downgrade"
            )
        with scratch.begin() as conn:
            assert conn.scalar(text("SELECT count(*) FROM stores")) == 1
            if reason == "preferences":
                assert (
                    conn.scalar(text("SELECT count(*) FROM discovery_preferences")) == 1
                )
                conn.execute(text("DELETE FROM discovery_preferences"))
            else:
                conn.execute(
                    text(
                        "UPDATE stores SET discovery_state=NULL,latitude=NULL,longitude=NULL"
                    )
                )
    command.downgrade(cfg, "c01c609afe41e")
    with scratch.connect() as conn:
        assert "discovery_preferences" not in inspect(conn).get_table_names()
        assert "latitude" not in {
            c["name"] for c in inspect(conn).get_columns("stores")
        }
        assert (
            conn.scalar(text("SELECT location FROM stores"))
            == "Actual merchant location"
        )
    command.upgrade(cfg, "e01c20261025c")
    with scratch.connect() as conn:
        assert conn.execute(
            text("SELECT discovery_state,latitude,longitude FROM stores")
        ).one() == (None, None, None)
    try:
        with scratch.begin() as conn:
            conn.execute(text("UPDATE stores SET latitude=91,longitude=0"))
    except DBAPIError:
        pass
    else:
        raise AssertionError("Out-of-range coordinates must fail at the DB boundary")
    # Durable new gallery receipts must not disappear during a rollback, even
    # after their image was removed. Multi-photo ordering and review provenance
    # also require an explicit export before schema rollback.
    with Session(scratch) as db, db.begin():
        store_id = db.scalar(select(Store.id))
        product = CatalogProduct(
            store_id=store_id,
            name="Migration photo product",
            category="Synthetic",
            quantity_kind="count",
            base_unit="item",
            price_basis_quantity=1,
            asking_price_minor=100,
        )
        db.add(product)
        db.flush()
        product_id = product.id
        assets = [
            MediaAsset(
                id=uuid4(),
                store_id=store_id,
                product_id=product_id,
                upload_command_id=uuid4() if i == 0 else None,
                upload_fingerprint="f" * 64 if i == 0 else None,
            )
            for i in range(2)
        ]
        db.add_all(assets)
        db.flush()
        asset_ids = [asset.id for asset in assets]

    for reason in ("upload receipts", "multiple photos"):
        try:
            command.downgrade(cfg, "e01b20261025b")
        except DBAPIError:
            pass
        else:
            raise AssertionError(f"Populated {reason} must block rollback")
        with Session(scratch) as db, db.begin():
            assert len(list(db.scalars(select(MediaAsset)))) == 2
            if reason == "upload receipts":
                asset = db.get(MediaAsset, asset_ids[0])
                asset.upload_command_id = None
                asset.upload_fingerprint = None
                db.add_all(
                    [
                        ProductPhoto(product_id=product_id, asset_id=ident, position=i)
                        for i, ident in enumerate(asset_ids)
                    ]
                )
            else:
                assert len(list(db.scalars(select(ProductPhoto)))) == 2
                db.execute(delete(ProductPhoto))
                db.execute(delete(MediaAsset))

    command.downgrade(cfg, "e01b20261025b")
    command.upgrade(cfg, "e01c20261025c")
    with Session(scratch) as db, db.begin():
        variant = CatalogVariant(product_id=product_id, sku="MIGRATION-REVIEW")
        db.add(variant)
        db.flush()
        now = datetime.now(timezone.utc)
        db.add(
            CatalogEquivalenceReview(
                variant_id=variant.id,
                canonical_key="synthetic-review",
                condition_key="new",
                delivery_basis_key="synthetic-pickup",
                facts_hash="f" * 64,
                operator_ref="migration-test",
                evidence_ref="synthetic-only",
                reviewed_at=now,
                expires_at=now + timedelta(days=1),
            )
        )
    try:
        command.downgrade(cfg, "e01a710de231f")
    except DBAPIError:
        pass
    else:
        raise AssertionError("Reviewed provenance must block rollback")
    with scratch.begin() as conn:
        assert (
            conn.scalar(text("SELECT count(*) FROM catalog_equivalence_reviews")) == 1
        )
    print(
        "PASS: gallery receipt/order and canonical provenance rollback guards preserve facts"
    )
    print(
        "PASS: fresh -> head; preferences and coordinate facts block downgrade; empty downgrade/re-upgrade preserves store and never infers location"
    )
finally:
    scratch.dispose()
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
    admin.dispose()
