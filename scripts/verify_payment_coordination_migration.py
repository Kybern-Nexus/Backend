"""Disposable C-02 financial/stock guards and populated rollback rehearsal."""

import os
import sys
from pathlib import Path
from uuid import uuid4
from datetime import datetime, timezone, timedelta

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verification.isolation import isolated_environment

os.environ.update(isolated_environment(os.environ))
name = "paycoord_verify_" + uuid4().hex[:12]
os.environ["DB_NAME"] = name
from api.v1.utils.config import settings
from api.v1.database import registry  # noqa: F401
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from sqlalchemy.exc import DBAPIError
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from api.v1.app.user.models.user_model import User
from api.v1.app.store.models.store_model import Store
from api.modules.catalog.models import CatalogProduct, CatalogVariant
from api.modules.commerce.models import CheckoutReview
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.payment_models import (
    PaymentAttempt,
    PaymentReceipt,
    PaymentRecovery,
    StockAllocation,
)

url = make_url(settings.DATABASE_URL)
admin = create_engine(url.set(database="backend_verify"), isolation_level="AUTOCOMMIT")
scratch = create_engine(url)
with admin.connect() as conn:
    conn.execute(text(f'CREATE DATABASE "{name}"'))
try:
    cfg = Config("alembic.ini")
    expected_head = ScriptDirectory.from_config(cfg).get_current_head()
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "c02a20261026a")
    command.upgrade(cfg, "head")
    now = datetime.now(timezone.utc)
    with Session(scratch) as db, db.begin():

        def put(row):
            db.add(row)
            db.flush()
            return row

        user = put(
            User(
                first_name="Synthetic",
                last_name="Payment migration",
                email="paycoord-migration@example.com",
            )
        )
        store = put(
            Store(
                owner_id=user.id,
                store_name="Synthetic payment migration",
                location="Synthetic",
                address="Synthetic",
            )
        )
        product = put(
            CatalogProduct(
                store_id=store.id,
                name="Synthetic",
                category="Grains",
                quantity_kind="measure",
                base_unit="kg",
                price_basis_quantity=1,
                asking_price_minor=100000,
            )
        )
        variant = put(
            CatalogVariant(product_id=product.id, sku="synthetic", on_hand_base=9)
        )
        review = put(
            CheckoutReview(
                buyer_id=user.id,
                store_id=store.id,
                client_id=uuid4(),
                request={},
                snapshot={},
                created_at=now,
                expires_at=now + timedelta(minutes=15),
            )
        )
        order = put(
            CheckoutOrder(
                buyer_id=user.id,
                store_id=store.id,
                review_id=review.id,
                client_id=uuid4(),
                reference="MP-SYNTHETIC-MIGRATION",
                snapshot={},
                financial_terms={},
                status="unpaid",
                created_at=now,
                expires_at=review.expires_at,
            )
        )
        attempt = put(
            PaymentAttempt(
                order_id=order.id,
                client_id=uuid4(),
                provider="synthetic",
                reference="synthetic-reference",
                quote={"payable_total_minor": 100000},
                fingerprint="0" * 64,
                state="created",
                created_at=now,
                expires_at=review.expires_at,
            )
        )
        put(
            PaymentReceipt(
                attempt_id=attempt.id,
                provider="synthetic",
                event_id="synthetic-event",
                charge_id="synthetic-charge",
                amount_minor=100000,
                currency="NGN",
                fingerprint="0" * 64,
                outcome="captured",
                received_at=now,
            )
        )
        put(
            PaymentRecovery(
                attempt_id=attempt.id,
                charge_id="synthetic-charge",
                currency="NGN",
                kind="manual_review",
                reason="synthetic",
                amount_minor=100000,
                state="open",
                created_at=now,
            )
        )
        put(
            StockAllocation(
                order_id=order.id,
                variant_id=variant.id,
                quantity_base=1,
                created_at=now,
            )
        )
    for sql in [
        "UPDATE commerce_payment_attempts SET quote='{}'",
        "UPDATE commerce_payment_receipts SET event_id='tamper'",
        "DELETE FROM commerce_payment_receipts",
        "UPDATE commerce_stock_allocations SET quantity_base=2",
        "DELETE FROM commerce_stock_allocations",
        "UPDATE commerce_payment_recoveries SET amount_minor=1",
    ]:
        try:
            with scratch.begin() as conn:
                conn.execute(text(sql))
        except DBAPIError:
            pass
        else:
            raise AssertionError(
                "Payment terms/audit/recovery amount must be immutable"
            )
    with scratch.begin() as conn:
        conn.execute(
            text("UPDATE commerce_checkout_orders SET status='payment_pending'")
        )
        conn.execute(text("UPDATE commerce_payment_attempts SET state='unknown'"))
    try:
        with scratch.begin() as conn:
            conn.execute(text("UPDATE commerce_checkout_orders SET status='cancelled'"))
    except DBAPIError:
        pass
    else:
        raise AssertionError("Uncertain payment cannot silently cancel")
    with scratch.begin() as conn:
        conn.execute(
            text(
                "UPDATE commerce_payment_attempts SET state='confirmed',settled_terms='{}'"
            )
        )
        conn.execute(text("UPDATE commerce_checkout_orders SET status='paid'"))
    for sql in [
        "UPDATE commerce_payment_attempts SET state='failed'",
        "UPDATE commerce_payment_attempts SET settled_terms=jsonb_build_object('tamper',true)",
        "UPDATE commerce_checkout_orders SET status='unpaid'",
    ]:
        try:
            with scratch.begin() as conn:
                conn.execute(text(sql))
        except DBAPIError:
            pass
        else:
            raise AssertionError(
                "Confirmed terms/states cannot be reversed by stale writes"
            )
    try:
        command.downgrade(cfg, "c02a20261026a")
    except DBAPIError:
        pass
    else:
        raise AssertionError("Populated payment state must block downgrade")
    with scratch.begin() as conn:
        assert (
            conn.scalar(text("SELECT version_num FROM alembic_version"))
            == expected_head
        )
        assert (
            conn.scalar(
                text(
                    "SELECT count(*) FROM pg_indexes WHERE indexname IN ('ix_payment_attempt_due','ix_payment_receipt_charge')"
                )
            )
            == 2
        )
        conn.execute(text("DELETE FROM commerce_checkout_orders"))
        assert conn.scalar(text("SELECT count(*) FROM commerce_payment_receipts")) == 0
    command.downgrade(cfg, "c02a20261026a")
    command.upgrade(cfg, "head")
    with scratch.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM commerce_checkout_reviews")) == 1
    print(
        "PASS: fresh/empty roundtrip, immutable terms/audit, guarded uncertainty and confirmation, populated rollback refusal, index rollback atomicity and deliberate parent cascade"
    )
finally:
    scratch.dispose()
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
    admin.dispose()
