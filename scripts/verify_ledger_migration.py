"""Disposable T-01 balanced journal migration, rollback and guarded audit rehearsal."""

import os
import sys
from pathlib import Path
from uuid import uuid4
from datetime import datetime, timezone, timedelta

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verification.isolation import isolated_environment

os.environ.update(isolated_environment(os.environ))
name = "ledger_verify_" + uuid4().hex[:16]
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
from api.modules.commerce.ledger_models import LedgerJournal, LedgerEntry
from api.modules.commerce.ledger import post

url = make_url(settings.DATABASE_URL)
admin = create_engine(url.set(database="backend_verify"), isolation_level="AUTOCOMMIT")
scratch = create_engine(url)
with admin.connect() as conn:
    conn.execute(text(f'CREATE DATABASE "{name}"'))
try:
    cfg = Config("alembic.ini")
    head = ScriptDirectory.from_config(cfg).get_current_head()
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "c02c20261026c")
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
                last_name="Ledger migration",
                email="ledger-migration@example.test",
            )
        )
        store = put(
            Store(
                owner_id=user.id,
                store_name="Synthetic ledger migration",
                location="Synthetic",
                address="Synthetic",
            )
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
                reference="MP-SYNTHETIC-LEDGER",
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
                reference="synthetic-ledger-migration",
                quote={"payable_total_minor": 100},
                fingerprint="0" * 64,
                state="created",
                created_at=now,
                expires_at=review.expires_at,
            )
        )
        row = post(
            db,
            attempt,
            order,
            kind="funding",
            key="0" * 64,
            entries=[
                (None, "provider_clearing", 100),
                (None, "provider_unallocated", -100),
            ],
            effective_at=now,
            now=now,
        )
        order_id, attempt_id, journal_id = order.id, attempt.id, row.id
    for sql in [
        "UPDATE commerce_ledger_journals SET amount_minor=101",
        "UPDATE commerce_ledger_journals SET sealed=FALSE",
        "DELETE FROM commerce_ledger_journals",
        "UPDATE commerce_ledger_entries SET amount_minor=1",
        "DELETE FROM commerce_ledger_entries",
        "INSERT INTO commerce_ledger_entries(journal_id,ordinal,account,amount_minor) SELECT id,3,'provider_clearing',1 FROM commerce_ledger_journals",
    ]:
        try:
            with scratch.begin() as conn:
                conn.execute(text(sql))
        except DBAPIError:
            pass
        else:
            raise AssertionError("Sealed journal/history mutation must fail")
    for sealed, delta in [(False, 0), (True, 1)]:
        try:
            with Session(scratch) as db, db.begin():
                row = LedgerJournal(
                    order_id=order_id,
                    attempt_id=attempt_id,
                    source_key=uuid4().hex,
                    fingerprint="1" * 64,
                    provenance={},
                    kind="funding",
                    provider="synthetic",
                    currency="NGN",
                    amount_minor=100,
                    entry_count=2,
                    effective_at=now,
                    recorded_at=now,
                    sealed=False,
                )
                db.add(row)
                db.flush()
                db.add_all(
                    [
                        LedgerEntry(
                            journal_id=row.id,
                            ordinal=1,
                            account="provider_clearing",
                            amount_minor=100,
                        ),
                        LedgerEntry(
                            journal_id=row.id,
                            ordinal=2,
                            account="provider_unallocated",
                            amount_minor=-100 + delta,
                        ),
                    ]
                )
                db.flush()
                if sealed:
                    row.sealed = True
                    db.flush()
        except DBAPIError:
            pass
        else:
            raise AssertionError("Incomplete/unbalanced commit must fail")
    try:
        command.downgrade(cfg, "c02c20261026c")
    except DBAPIError:
        pass
    else:
        raise AssertionError("Populated ledger rollback must fail")
    with scratch.begin() as conn:
        assert conn.scalar(text("SELECT version_num FROM alembic_version")) == head
        assert conn.scalar(text("SELECT count(*) FROM commerce_ledger_journals")) == 1
        conn.execute(
            text("DELETE FROM commerce_checkout_orders WHERE id=:id"), {"id": order_id}
        )
        assert conn.scalar(text("SELECT count(*) FROM commerce_ledger_journals")) == 0
        assert conn.scalar(text("SELECT count(*) FROM commerce_ledger_entries")) == 0
    command.downgrade(cfg, "c02c20261026c")
    command.upgrade(cfg, "head")
    with scratch.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM commerce_checkout_reviews")) == 1
    print(
        "PASS: fresh/empty roundtrip, sealed/balanced commit guards, immutable audit, populated rollback refusal, atomic rollback and deliberate parent cleanup"
    )
finally:
    scratch.dispose()
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
    admin.dispose()
