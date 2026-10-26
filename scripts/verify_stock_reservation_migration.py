"""Disposable reservation schema, immutable audit and populated rollback proof."""

import os
import sys
from pathlib import Path
from uuid import uuid4
from datetime import datetime, timezone, timedelta

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verification.isolation import isolated_environment

os.environ.update(isolated_environment(os.environ))
name = "holds_verify_" + uuid4().hex[:16]
os.environ["DB_NAME"] = name
from api.v1.utils.config import settings
from api.v1.database import registry  # noqa: F401
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from sqlalchemy.exc import DBAPIError
from alembic import command
from alembic.config import Config
from api.v1.app.user.models.user_model import User
from api.v1.app.store.models.store_model import Store
from api.modules.catalog.models import CatalogProduct, CatalogVariant, CatalogUnit
from api.modules.conversations.models import Conversation, NegotiationSession
from api.modules.offers.models import Offer, Agreement
from api.modules.commerce.reservation_models import (
    StockReservation,
    StockReservationEvent,
)

url = make_url(settings.DATABASE_URL)
admin = create_engine(url.set(database="backend_verify"), isolation_level="AUTOCOMMIT")
scratch = create_engine(url)
with admin.connect() as conn:
    conn.execute(text(f'CREATE DATABASE "{name}"'))
try:
    cfg = Config("alembic.ini")
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "c01h20261026h")
    command.upgrade(cfg, "head")
    now = datetime.now(timezone.utc)
    with Session(scratch) as db, db.begin():

        def put(row):
            db.add(row)
            db.flush()
            return row

        actor = put(
            User(
                first_name="Synthetic",
                last_name="Migration",
                email="holds-migration@example.com",
            )
        )
        store = put(
            Store(
                owner_id=actor.id,
                store_name="Synthetic migration hold",
                address="Synthetic",
                location="Synthetic",
            )
        )
        product = put(
            CatalogProduct(
                store_id=store.id,
                name="Synthetic rice",
                category="Grains",
                quantity_kind="measure",
                base_unit="kg",
                price_basis_quantity=1,
                asking_price_minor=100000,
            )
        )
        variant = put(
            CatalogVariant(
                product_id=product.id, sku="synthetic", on_hand_base=2, reserved_base=1
            )
        )
        unit = put(
            CatalogUnit(
                variant_id=variant.id,
                name="kg",
                base_units_per_unit=1,
                minimum_quantity=1,
                increment=1,
            )
        )
        conv = put(Conversation(store_id=store.id, buyer_id=actor.id))
        neg = put(
            NegotiationSession(
                conversation_id=conv.id,
                product_id=product.id,
                variant_id=variant.id,
                unit_id=unit.id,
                quantity=1,
            )
        )
        offer = put(
            Offer(
                negotiation_id=neg.id,
                client_id=uuid4(),
                issuer_id=actor.id,
                issuer_kind="seller",
                request={},
                total_minor=100000,
                terms={},
                fingerprint="0" * 64,
                issued_epoch=1,
                created_at=now,
                expires_at=now + timedelta(days=1),
            )
        )
        agreement = put(
            Agreement(
                offer_id=offer.id,
                negotiation_id=neg.id,
                buyer_id=actor.id,
                total_minor=100000,
                terms={},
                created_at=now,
                expires_at=offer.expires_at,
            )
        )
        hold = put(
            StockReservation(
                agreement_id=agreement.id,
                variant_id=variant.id,
                quantity_base=1,
                state="active",
                created_at=now,
                expires_at=now + timedelta(minutes=30),
            )
        )
        put(
            StockReservationEvent(
                reservation_id=hold.id, kind="created", reserved_after=1, created_at=now
            )
        )
    for sql in [
        "UPDATE commerce_stock_reservations SET quantity_base=2",
        "UPDATE commerce_stock_reservation_events SET kind='released'",
        "DELETE FROM commerce_stock_reservation_events",
    ]:
        try:
            with scratch.begin() as conn:
                conn.execute(text(sql))
        except DBAPIError:
            pass
        else:
            raise AssertionError("Reservation terms and audit must be immutable")
    try:
        command.downgrade(cfg, "c01h20261026h")
    except DBAPIError:
        pass
    else:
        raise AssertionError("Populated hold history must block downgrade")
    with scratch.begin() as conn:
        assert (
            conn.scalar(text("SELECT count(*) FROM commerce_stock_reservations")) == 1
        )
        conn.execute(text("UPDATE commerce_stock_reservations SET state='released'"))
        conn.execute(text("UPDATE catalog_variants SET reserved_base=0"))
    try:
        with scratch.begin() as conn:
            conn.execute(text("UPDATE commerce_stock_reservations SET state='active'"))
    except DBAPIError:
        pass
    else:
        raise AssertionError("Terminal reservations cannot be reactivated")
    with scratch.begin() as conn:
        conn.execute(text("DELETE FROM commerce_stock_reservations"))
        assert (
            conn.scalar(text("SELECT count(*) FROM commerce_stock_reservation_events"))
            == 0
        )
    command.downgrade(cfg, "c01h20261026h")
    command.upgrade(cfg, "head")
    with scratch.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM negotiation_agreements")) == 1
    print(
        "PASS: fresh/empty roundtrip, immutable reservation/audit, lifecycle guard, populated rollback refusal and deliberate parent cascade"
    )
finally:
    scratch.dispose()
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
    admin.dispose()
