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
    db.execute(text(f"ALTER DATABASE \"{name}\" SET timezone TO 'America/New_York'"))
try:
    cfg = Config("alembic.ini")
    head = ScriptDirectory.from_config(cfg).get_current_head()
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "t01a20261026a")
    command.upgrade(cfg, "t02b20261027b")
    # Cross the November DST boundary to prove elapsed hours, not calendar days.
    now = datetime(2026, 10, 31, 12, tzinfo=timezone.utc)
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
        proof = put(
            LifecycleEvent(
                order_id=order.id,
                client_id=uuid4(),
                sequence=2,
                kind="handover_verified",
                fingerprint="2" * 64,
                data={"item_ids": [str(item.id)]},
                occurred_at=now,
            )
        )
        store_id, review_id = store.id, review.id
        order_id, buyer_id, item_id, proof_id = order.id, buyer.id, item.id, proof.id
    command.upgrade(cfg, "head")
    from api.modules.commerce.receipt_models import (
        ReceiptConfirmation,
        ReceiptItem,
        ReceiptReminder,
    )
    from api.modules.commerce.payout_models import EligibilityAttestation
    from api.modules.commerce.execution_models import ItemRelease, ItemReleaseReceipt
    from api.modules.commerce.orchestration_models import (
        ReleaseIntent,
        ReleaseResponse,
        FinanceCaseEvent,
    )
    from api.modules.commerce.finance_cases import open_case
    from api.infrastructure.jobs.models import PersistedDeadline
    from sqlalchemy import select

    with Session(scratch) as db, db.begin():
        deadline = db.scalar(
            select(PersistedDeadline).where(
                PersistedDeadline.event_type == "commerce.release.review",
                PersistedDeadline.refs["handover_id"].astext == str(proof_id),
            )
        )
        assert deadline and deadline.due_at == now + timedelta(days=3)
        db.add(
            EligibilityAttestation(
                store_id=store_id,
                provider="synthetic_migration",
                beneficiary_token="synthetic-beneficiary",
                event_id=str(uuid4()),
                fingerprint="5" * 64,
                observed_at=now,
                expires_at=now + timedelta(hours=24),
                facts={"kyc_verified": True, "bank_verified": True, "revoked": False},
                recorded_at=now,
            )
        )
        receipt = ReceiptConfirmation(
            order_id=order_id,
            buyer_id=buyer_id,
            handover_id=proof_id,
            client_id=uuid4(),
            fingerprint="3" * 64,
            confirmed_at=now,
        )
        db.add(receipt)
        db.flush()
        db.add(ReceiptItem(receipt_id=receipt.id, item_id=item_id, quantity=1))
        released = ItemRelease(
            order_id=order_id,
            item_id=item_id,
            provider="synthetic",
            event_id=str(uuid4()),
            operation_id=str(uuid4()),
            fingerprint="6" * 64,
            coverage_version=uuid4(),
            cumulative_quantity=1,
            cumulative_minor=97,
            amount_minor=97,
            observed_at=now,
            recorded_at=now,
        )
        db.add(released)
        db.flush()
        db.add(
            ItemReleaseReceipt(
                release_id=released.id,
                provider="synthetic",
                event_id=str(uuid4()),
                fingerprint="7" * 64,
            )
        )
    with Session(scratch) as db, db.begin():
        intent = ReleaseIntent(
            order_id=order_id,
            item_id=item_id,
            provider="synthetic",
            reference="synthetic-migration-" + uuid4().hex,
            coverage_version=uuid4(),
            cumulative_quantity=1,
            amount_minor=97,
            fingerprint="8" * 64,
            state="prepared",
            created_at=now,
        )
        db.add(intent)
        db.flush()
        db.add(
            ReleaseResponse(
                intent_id=intent.id,
                provider="synthetic",
                event_id=str(uuid4()),
                fingerprint="9" * 64,
                facts={"outcome": "pending"},
                recorded_at=now,
            )
        )
        case = open_case(
            db, "release", intent.id, "synthetic_proof", financial_hold=True, now=now
        )
        db.add(
            FinanceCaseEvent(
                case_id=case.id,
                client_id=uuid4(),
                actor_id=buyer_id,
                action="keep_held",
                fingerprint="a" * 64,
                occurred_at=now,
            )
        )
    with Session(scratch) as db, db.begin():
        for kind, hours in [
            ("commerce.receipt.remind_first", 24),
            ("commerce.receipt.remind_final", 48),
        ]:
            deadline = db.scalar(
                select(PersistedDeadline).where(
                    PersistedDeadline.event_type == kind,
                    PersistedDeadline.refs["handover_id"].astext == str(proof_id),
                )
            )
            assert deadline and deadline.due_at == now + timedelta(hours=hours)
        db.add(
            ReceiptReminder(
                order_id=order_id,
                buyer_id=buyer_id,
                handover_id=proof_id,
                stage=24,
                due_at=now + timedelta(hours=24),
                confirmation_due_at=now + timedelta(hours=72),
                state="suppressed",
                reason="no_pending_items",
                items=[],
                recorded_at=now + timedelta(hours=24),
            )
        )
    try:
        with Session(scratch) as db, db.begin():
            receipt = ReceiptConfirmation(
                order_id=order_id,
                buyer_id=buyer_id,
                handover_id=proof_id,
                client_id=uuid4(),
                fingerprint="4" * 64,
                confirmed_at=now,
            )
            db.add(receipt)
            db.flush()
            db.add(ReceiptItem(receipt_id=receipt.id, item_id=item_id, quantity=1))
            db.flush()
    except DBAPIError:
        pass
    else:
        raise AssertionError("Cumulative receipt quantity must not exceed paid scope")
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
        "UPDATE commerce_receipt_confirmations SET fingerprint='changed'",
        "DELETE FROM commerce_receipt_confirmations",
        "UPDATE commerce_receipt_items SET quantity=2",
        "DELETE FROM commerce_receipt_items",
        "UPDATE commerce_receipt_reminders SET items='[]'",
        "DELETE FROM commerce_receipt_reminders",
        "UPDATE commerce_payout_eligibility SET facts='{}'",
        "DELETE FROM commerce_payout_eligibility",
        "UPDATE commerce_item_releases SET amount_minor=1",
        "DELETE FROM commerce_item_releases",
        "UPDATE commerce_item_release_receipts SET fingerprint='changed'",
        "DELETE FROM commerce_item_release_receipts",
        "UPDATE commerce_release_intents SET amount_minor=1",
        "DELETE FROM commerce_release_intents",
        "UPDATE commerce_release_responses SET facts='{}'",
        "DELETE FROM commerce_release_responses",
        "UPDATE commerce_finance_cases SET financial_hold=false",
        "DELETE FROM commerce_finance_cases",
        "UPDATE commerce_finance_case_events SET fingerprint='changed'",
        "DELETE FROM commerce_finance_case_events",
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
            "commerce_receipt_confirmations",
            "commerce_receipt_items",
            "commerce_receipt_reminders",
            "commerce_item_releases",
            "commerce_item_release_receipts",
            "commerce_release_intents",
            "commerce_release_responses",
        ]:
            assert db.scalar(text(f"SELECT count(*) FROM {table}")) == 0
    with scratch.begin() as db:
        db.execute(
            text("DELETE FROM commerce_checkout_reviews WHERE id=:id"),
            {"id": review_id},
        )
        db.execute(text("DELETE FROM stores WHERE id=:id"), {"id": store_id})
        assert db.scalar(text("SELECT count(*) FROM commerce_finance_cases")) == 0
        assert db.scalar(text("SELECT count(*) FROM commerce_finance_case_events")) == 0
    command.downgrade(cfg, "t01a20261026a")
    command.upgrade(cfg, "head")
    print(
        "PASS: fresh/empty roundtrip, frozen scope/deadline/history and cumulative receipt guards, original 72-hour DST-safe backfill, populated rollback refusal, atomic rollback and deliberate parent cleanup"
    )
finally:
    scratch.dispose()
    with admin.connect() as db:
        db.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
    admin.dispose()
