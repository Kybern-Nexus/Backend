"""Real transaction provenance, one-time publication and private account status."""

from datetime import timedelta
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor
import pytest
from fastapi import HTTPException
from sqlalchemy import select, delete
from verification.test_catalog import catalog, identity, work, seeded  # noqa: F401
from api.modules.catalog import service, schemas
from api.modules.catalog.models import CatalogProduct
from api.modules.commerce import benefits as b
from api.modules.commerce.benefit_models import MerchantActivation, WaitlistEntry
from api.infrastructure.jobs.models import utcnow
from api.v1.app.user.models.user_model import User
from api.v1.app.store.models.store_model import Store

pytestmark = pytest.mark.integration


@pytest.fixture
def benefits(request):
    scope = request.getfixturevalue("catalog")
    factory, actor, store_id = scope
    with factory.begin() as db:
        user = db.get(User, actor)
        user.email = user.email.replace("@example.test", "@example.com")
        email = user.email
        b.record_waitlist_entry(
            db,
            email=email.upper(),
            joined_at=utcnow() - timedelta(days=1),
            source_ref="synthetic-waitlist-import",
        )
    try:
        yield scope
    finally:
        with factory.begin() as db:
            db.execute(
                delete(MerchantActivation).where(
                    MerchantActivation.merchant_id == actor
                )
            )
            db.execute(
                delete(WaitlistEntry).where(
                    WaitlistEntry.email_digest == b.email_digest(email)
                )
            )


def activate(scope):
    factory, actor, store_id = scope
    with factory.begin() as db:
        b.record_first_activation(db, db.get(Store, store_id))
        return b.merchant_status(db, actor)


def test_reads_do_not_start_clock_and_draft_or_closed_stores_do_not_activate(benefits):
    factory, actor, store_id = benefits
    assert activate(benefits)["status"] == "eligible_awaiting_activation"
    seeded(benefits)
    with factory.begin() as db:
        db.get(Store, store_id).accepting_orders = False
    assert activate(benefits)["status"] == "eligible_awaiting_activation"
    with factory.begin() as db:
        db.get(Store, store_id).accepting_orders = True
    result = activate(benefits)
    assert result["waiver_active"] and not result["billing_enabled"]
    assert result["waiver_ends_at"] - result["activated_at"] == timedelta(days=30)
    with factory() as db:
        assert b.merchant_status(
            db, actor, at=result["waiver_ends_at"] - timedelta(microseconds=1)
        )["waiver_active"]
        assert not b.merchant_status(db, actor, at=result["waiver_ends_at"])[
            "waiver_active"
        ]


def test_real_catalog_publication_hook_and_reopen_preserve_timestamp(benefits):
    factory, actor, store_id = benefits
    product_id, _, _ = seeded(benefits)
    with factory.begin() as db:
        product = db.get(CatalogProduct, product_id)
        product.state = "draft"
    with factory.begin() as db:
        product = db.get(CatalogProduct, product_id)
        service.update_product(
            db,
            db.get(User, actor),
            product_id,
            schemas.ProductUpdate(expected_version=product.version, state="published"),
        )
        first = b.merchant_status(db, actor)
        assert first["waiver_active"]
    with factory.begin() as db:
        db.get(Store, store_id).accepting_orders = False
    with factory.begin() as db:
        db.get(Store, store_id).accepting_orders = True
        b.record_first_activation(db, db.get(Store, store_id))
        assert b.merchant_status(db, actor)["activated_at"] == first["activated_at"]


def test_concurrent_activation_keeps_one_claim_and_first_timestamp(benefits):
    seeded(benefits)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: activate(benefits), range(2)))
    assert results[0]["activated_at"] == results[1]["activated_at"]
    with benefits[0]() as db:
        assert (
            len(
                list(
                    db.scalars(
                        select(MerchantActivation).where(
                            MerchantActivation.merchant_id == benefits[1]
                        )
                    )
                )
            )
            == 1
        )
        assert (
            db.scalar(
                select(WaitlistEntry).where(WaitlistEntry.claimed_by == benefits[1])
            )
            is not None
        )


def test_historical_unknown_and_late_import_never_guess_waiver(benefits):
    factory, actor, store_id = benefits
    with factory.begin() as db:
        db.add(MerchantActivation(merchant_id=actor, historical_unknown=True))
    seeded(benefits)
    assert activate(benefits)["status"] == "activation_history_requires_review"
    with factory.begin() as db:
        db.execute(
            delete(MerchantActivation).where(MerchantActivation.merchant_id == actor)
        )
        db.execute(
            delete(WaitlistEntry).where(
                WaitlistEntry.claimed_by.is_(None),
                WaitlistEntry.source_ref == "synthetic-waitlist-import",
            )
        )
    first = activate(benefits)
    assert first["status"] == "not_eligible"
    with factory.begin() as db:
        b.record_waitlist_entry(
            db,
            email=db.get(User, actor).email,
            joined_at=first["activated_at"] - timedelta(days=1),
            source_ref="synthetic-waitlist-import",
        )
    assert activate(benefits)["status"] == "eligibility_requires_review"


def test_spent_email_benefit_and_unverified_identity_cannot_claim(benefits):
    factory, actor, store_id = benefits
    seeded(benefits)
    with factory.begin() as db:
        row = db.scalar(
            select(WaitlistEntry).where(
                WaitlistEntry.email_digest == b.email_digest(db.get(User, actor).email)
            )
        )
        row.claimed_by = uuid4()
    assert not activate(benefits)["waiver_active"]
    with factory.begin() as db:
        db.get(User, actor).email_verified = False
        with pytest.raises(HTTPException):
            b.merchant_status(db, actor)


def test_waitlist_provenance_is_validated_and_immutable(benefits):
    with benefits[0].begin() as db:
        email = db.get(User, benefits[1]).email
        with pytest.raises(ValueError, match="different"):
            b.record_waitlist_entry(
                db,
                email=email,
                joined_at=utcnow() - timedelta(days=1),
                source_ref="different-source",
            )
        with pytest.raises(ValueError):
            b.record_waitlist_entry(
                db,
                email=email,
                joined_at=utcnow() + timedelta(days=1),
                source_ref="future",
            )
        with pytest.raises(ValueError):
            b.record_waitlist_entry(
                db, email="not-email", joined_at=utcnow(), source_ref="invalid"
            )


def test_private_http_is_cookie_owned_read_only_and_has_no_provenance(benefits):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from api.modules.commerce.benefits_http import router
    from api.infrastructure.identity.http import router as auth_router
    from api.infrastructure.identity.boundary import BrowserBoundary
    from api.infrastructure.identity import sessions
    from api.v1.database import db as database
    from api.v1.utils.config import settings

    app = FastAPI()
    app.include_router(router)
    app.include_router(auth_router)
    app.add_middleware(BrowserBoundary)

    def dependency():
        with benefits[0]() as db:
            yield db

    app.dependency_overrides[database.get_db] = dependency
    with benefits[0].begin() as db:
        pair = sessions.create(db, db.get(User, benefits[1]), settings)
    with TestClient(app, headers={"Origin": settings.CORS_ORIGINS[0]}) as client:
        target = "/api/v1/commerce/merchant-benefits"
        assert client.get(target).status_code == 401
        client.cookies.set(sessions.cookie_names(settings)["access"], pair.access)
        result = client.get(target)
        assert (
            result.status_code == 200 and "no-store" in result.headers["cache-control"]
        )
        assert result.json()["status"] == "eligible_awaiting_activation"
        assert "synthetic-waitlist-import" not in result.text
        assert str(benefits[1]) not in result.text
        assert client.post(target, json={"waiver_active": True}).status_code in {
            403,
            405,
        }


def test_replacement_store_cannot_restart_the_same_merchants_clock(benefits):
    factory, actor, store_id = benefits
    seeded(benefits)
    first = activate(benefits)
    with factory() as db:
        tx = db.begin()
        try:
            db.get(Store, store_id).deleted_at = utcnow()
            db.flush()
            replacement = Store(
                owner_id=actor,
                store_name="Synthetic replacement " + str(uuid4()),
                location="Synthetic",
                address="Synthetic",
            )
            db.add(replacement)
            db.flush()
            db.add(
                CatalogProduct(
                    store_id=replacement.id,
                    name="Synthetic replacement product",
                    category="General",
                    quantity_kind="count",
                    base_unit="item",
                    price_basis_quantity=1,
                    asking_price_minor=100,
                    state="published",
                )
            )
            db.flush()
            b.record_first_activation(db, replacement)
            assert b.merchant_status(db, actor)["activated_at"] == first["activated_at"]
            assert db.get(MerchantActivation, actor).store_id == store_id
        finally:
            tx.rollback()


def test_operator_import_dry_run_apply_and_replay_are_private(benefits, tmp_path):
    import json
    import os
    import subprocess
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    with benefits[0]() as db:
        email = db.get(User, benefits[1]).email
    payload = tmp_path / "synthetic-waitlist.json"
    payload.write_text(
        json.dumps(
            [
                {
                    "email": email,
                    "joined_at": (utcnow() - timedelta(days=1)).isoformat(),
                    "source_ref": "synthetic-operator-import",
                }
            ]
        )
    )
    with benefits[0].begin() as db:
        db.execute(
            delete(WaitlistEntry).where(
                WaitlistEntry.email_digest == b.email_digest(email)
            )
        )

    def run(*flags):
        result = subprocess.run(
            [
                sys.executable,
                str(root / "scripts/import_merchant_waitlist.py"),
                str(payload),
                *flags,
            ],
            cwd=root,
            env=dict(os.environ),
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stderr
        assert email not in result.stdout + result.stderr
        return result.stdout

    assert "dry run" in run()
    with benefits[0]() as db:
        assert db.get(WaitlistEntry, b.email_digest(email)) is None
    assert "committed" in run("--apply")
    assert "committed" in run("--apply")
    with benefits[0]() as db:
        entry = db.get(WaitlistEntry, b.email_digest(email))
        assert (
            entry.source_ref == "synthetic-operator-import" and entry.claimed_by is None
        )
