"""Disposable T-02 frozen-scope guards and populated rollback rehearsal."""

import os
import sys
from pathlib import Path
from uuid import uuid4
from datetime import datetime, timezone, timedelta

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verification.isolation import isolated_environment

os.environ.update(isolated_environment(os.environ))
name = "fulfil_verify_" + uuid4().hex[:16]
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
from api.modules.commerce.models import CheckoutReview
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.payment_models import PaymentAttempt
from api.modules.commerce.ledger_models import LedgerItem
from api.modules.commerce.shipment_models import (
    OrderFulfilment,
    FulfilmentItem,
    FulfilmentEvent,
    FulfilmentControl,
    LifecycleEvent,
)

url = make_url(settings.DATABASE_URL)
admin = create_engine(url.set(database="backend_verify"), isolation_level="AUTOCOMMIT")
scratch = create_engine(url)
with admin.connect() as db:
    db.execute(text(f'CREATE DATABASE "{name}"'))
try:
    cfg = Config("alembic.ini")
    head = ScriptDirectory.from_config(cfg).get_current_head()
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "t01a20261026a")
    command.upgrade(cfg, "head")
    now = datetime.now(timezone.utc)
    with Session(scratch) as db, db.begin():

        def put(row):
            db.add(row)
            db.flush()
            return row

        buyer = put(
            User(
                first_name="Synthetic",
                last_name="Fulfilment",
                email="fulfilment-migration@example.test",
            )
        )
        store = put(
            Store(
                owner_id=buyer.id,
                store_name="Synthetic fulfilment migration",
                location="Synthetic",
                address="Synthetic",
            )
        )
        review = put(
            CheckoutReview(
                buyer_id=buyer.id,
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
                buyer_id=buyer.id,
                store_id=store.id,
                review_id=review.id,
                client_id=uuid4(),
                reference="MP-SYNTHETIC-FULFIL",
                status="unpaid",
                snapshot={},
                financial_terms={},
                created_at=now,
                expires_at=review.expires_at,
            )
        )
        attempt = put(
            PaymentAttempt(
                order_id=order.id,
                client_id=uuid4(),
                provider="synthetic",
                reference="synthetic-fulfilment",
                quote={},
                fingerprint="0" * 64,
                state="confirmed",
                created_at=now,
                expires_at=review.expires_at,
            )
        )
        order.status = "paid"
        db.flush()
        item = put(
            LedgerItem(
                order_id=order.id,
                attempt_id=attempt.id,
                line_key=uuid4(),
                quantity=1,
                terms={},
                commission_basis_minor=100,
                paid_merchandise_minor=100,
                commission_minor=3,
                provider_fee_minor=0,
                buyer_tax_minor=0,
                seller_tax_minor=0,
                fulfilment_minor=0,
                seller_net_minor=97,
                created_at=now,
            )
        )
        row = put(
            OrderFulfilment(
                order_id=order.id,
                attempt_id=attempt.id,
                method="pickup",
                state="preparing",
                revision=0,
                paid_at=now,
                action_due_at=now + timedelta(days=1),
                terms={},
                created_at=now,
            )
        )
        put(FulfilmentItem(order_id=row.order_id, item_id=item.id, quantity=1))
        put(
            FulfilmentEvent(
                order_id=row.order_id,
                client_id=uuid4(),
                kind="payment_confirmed",
                fingerprint="0" * 64,
                data={},
                occurred_at=now,
            )
        )
        put(FulfilmentControl(order_id=order.id, revision=1, failed_attempts=0))
        put(
            LifecycleEvent(
                order_id=order.id,
                client_id=uuid4(),
                sequence=1,
                kind="ready",
                fingerprint="1" * 64,
                data={},
                occurred_at=now,
            )
        )
        order_id = order.id
    for sql in [
        "UPDATE commerce_order_fulfilments SET action_due_at=action_due_at+interval '1 day'",
        "UPDATE commerce_order_fulfilments SET state='dispatched',revision=1",
        "DELETE FROM commerce_order_fulfilments",
        "UPDATE commerce_fulfilment_items SET quantity=2",
        "DELETE FROM commerce_fulfilment_items",
        "UPDATE commerce_fulfilment_events SET data='{}'",
        "DELETE FROM commerce_fulfilment_events",
        "UPDATE commerce_fulfilment_lifecycle SET data='{}'",
        "DELETE FROM commerce_fulfilment_lifecycle",
    ]:
        try:
            with scratch.begin() as db:
                db.execute(text(sql))
        except DBAPIError:
            pass
        else:
            raise AssertionError(
                "Frozen scope/deadline/history guard must reject mutation"
            )
    try:
        command.downgrade(cfg, "t01a20261026a")
    except DBAPIError:
        pass
    else:
        raise AssertionError("Populated fulfilment must block rollback")
    with scratch.begin() as db:
        assert db.scalar(text("SELECT version_num FROM alembic_version")) == head
        db.execute(
            text("DELETE FROM commerce_checkout_orders WHERE id=:id"), {"id": order_id}
        )
        for table in [
            "commerce_order_fulfilments",
            "commerce_fulfilment_items",
            "commerce_fulfilment_events",
            "commerce_fulfilment_lifecycle",
            "commerce_fulfilment_controls",
        ]:
            assert db.scalar(text(f"SELECT count(*) FROM {table}")) == 0
    command.downgrade(cfg, "t01a20261026a")
    command.upgrade(cfg, "head")
    print(
        "PASS: fresh/empty roundtrip, frozen scope/deadline/history guards, populated rollback refusal, atomic rollback and deliberate parent cleanup"
    )
finally:
    scratch.dispose()
    with admin.connect() as db:
        db.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
    admin.dispose()
