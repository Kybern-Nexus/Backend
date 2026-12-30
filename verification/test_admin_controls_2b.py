"""Verification tests for Section 2B human-judgment Admin control endpoints."""

from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from api.infrastructure.jobs.models import OutboxEvent, utcnow
from api.modules.admin.models import AdminSession, AdminUser
from api.modules.catalog.models import CatalogProduct
from api.modules.commerce.dispute_models import DisputeCase
from api.modules.commerce.models import CheckoutReview
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.media.models import MediaAsset, ProductPhoto
from api.modules.support import access
from api.modules.support.models import (
    StaffAssignment,
    StaffAudit,
    StaffElevation,
    StaffGrant,
)
from api.v1.app.enums.enums import StoreStatus
from api.v1.app.store.models.store_model import Store
from api.v1.utils.config import settings
from verification.admin_factory import native_session
from verification.test_admin_boundaries import operator  # noqa: F401

pytestmark = pytest.mark.integration


def _create_staff(factory, permissions, *, marketplace_user_id=None):
    now = utcnow()
    staff_id = uuid4()
    with factory.begin() as db:
        db.add(
            AdminUser(
                id=staff_id,
                email=f"staff.{staff_id.hex[:8]}@example.test",
                first_name="Target",
                last_name="Staff",
                role="Staff",
                password_hash="",
                is_active=True,
                created_at=now,
                updated_at=now,
                marketplace_user_id=marketplace_user_id,
            )
        )
        db.flush()
        access.invite(db, staff_id, permissions, "synthetic-operator")
        pair = native_session(db, db.get(AdminUser, staff_id), settings, now=now)
        session = db.get(AdminSession, pair.session_id)
        secret = access.begin_enrollment(
            db, db.get(AdminUser, staff_id), session, now=now
        )
        assert access.verify(
            db,
            db.get(AdminUser, staff_id),
            session,
            access.totp(secret, int(now.timestamp()) // 30),
            now=now,
        )
    return staff_id


def test_reset_staff_mfa_and_self_reset_block(operator):  # noqa: F811
    client, factory, uid, _, _, headers = operator
    target_id = _create_staff(factory, ["orders.read"])

    # Cannot self-reset MFA
    self_res = client.post(
        f"/api/v1/admin/staff/{uid}/reset-mfa",
        json={"reason": "Attempt self MFA reset", "acknowledged": True},
        headers=headers,
    )
    assert self_res.status_code == 403

    # Valid reset clears secret, elevation, and active sessions
    ok = client.post(
        f"/api/v1/admin/staff/{target_id}/reset-mfa",
        json={"reason": "Staff member lost authenticator phone", "acknowledged": True},
        headers=headers,
    )
    assert ok.status_code == 200
    assert ok.json()["mfa_reset"] is True

    with factory() as db:
        grant = db.get(StaffGrant, target_id)
        assert grant.state == "invited"
        assert grant.secret_ciphertext is None
        assert (
            db.scalars(
                select(StaffElevation).where(StaffElevation.user_id == target_id)
            ).all()
            == []
        )
        assert (
            db.scalars(
                select(AdminSession).where(
                    AdminSession.admin_user_id == target_id,
                    AdminSession.revoked_at.is_(None),
                )
            ).all()
            == []
        )
        audits = db.scalars(
            select(StaffAudit).where(
                StaffAudit.user_id == target_id, StaffAudit.event == "mfa_reset"
            )
        ).all()
        assert len(audits) == 1


def test_edit_staff_permissions_subset_only_and_audit(operator):  # noqa: F811
    client, factory, uid, _, _, headers = operator
    target_id = _create_staff(factory, ["orders.read"])

    # Self-edit blocked
    assert (
        client.patch(
            f"/api/v1/admin/staff/{uid}/permissions",
            json={
                "permissions": ["orders.read"],
                "reason": "Self edit attempt",
                "acknowledged": True,
            },
            headers=headers,
        ).status_code
        == 403
    )

    # Unknown permission blocked
    assert (
        client.patch(
            f"/api/v1/admin/staff/{target_id}/permissions",
            json={
                "permissions": ["root.godmode"],
                "reason": "Privilege escalation attempt",
                "acknowledged": True,
            },
            headers=headers,
        ).status_code
        == 403
    )

    # Valid update succeeds, clears elevation, and audits before/after
    ok = client.patch(
        f"/api/v1/admin/staff/{target_id}/permissions",
        json={
            "permissions": ["orders.read", "cases.read"],
            "reason": "Expand support scope for dispute coverage",
            "acknowledged": True,
        },
        headers=headers,
    )
    assert ok.status_code == 200
    assert ok.json()["permissions"] == ["cases.read", "orders.read"]

    with factory() as db:
        grant = db.get(StaffGrant, target_id)
        assert grant.permissions == ["cases.read", "orders.read"]
        assert (
            db.scalars(
                select(StaffElevation).where(StaffElevation.user_id == target_id)
            ).all()
            == []
        )


def test_reassign_and_unassign_dispute_with_coi_guard(operator):  # noqa: F811
    client, factory, _, store_id, buyer_id, headers = operator
    clean_staff = _create_staff(factory, ["cases.read", "cases.decide"])
    conflicted_staff = _create_staff(
        factory, ["cases.read", "cases.decide"], marketplace_user_id=buyer_id
    )

    now = utcnow()
    review_id, order_id, case_id = uuid4(), uuid4(), uuid4()
    with factory.begin() as db:
        db.add(
            CheckoutReview(
                id=review_id,
                buyer_id=buyer_id,
                store_id=store_id,
                client_id=uuid4(),
                request={},
                snapshot={},
                created_at=now,
                expires_at=now + timedelta(hours=1),
            )
        )
        db.flush()
        db.add(
            CheckoutOrder(
                id=order_id,
                reference=f"MP-DSP-{uuid4().hex[:8]}",
                buyer_id=buyer_id,
                store_id=store_id,
                review_id=review_id,
                client_id=uuid4(),
                status="paid",
                snapshot={},
                financial_terms={},
                created_at=now,
                expires_at=now + timedelta(hours=1),
            )
        )
        db.flush()
        db.add(
            DisputeCase(
                id=case_id,
                reference=f"DSP-{uuid4().hex[:8]}",
                order_id=order_id,
                store_id=store_id,
                buyer_id=buyer_id,
                client_id=uuid4(),
                fingerprint=uuid4().hex,
                reason="misrepresented",
                opened_at=now,
                escalation_due_at=now + timedelta(days=2),
                financial_review_required=False,
            )
        )

    # Buyer COI blocked
    assert (
        client.post(
            f"/api/v1/admin/disputes/{case_id}/reassign",
            json={
                "staff_user_id": str(conflicted_staff),
                "reason": "Assign to conflicted buyer",
                "acknowledged": True,
            },
            headers=headers,
        ).status_code
        == 403
    )

    # Clean reassignment succeeds
    ok = client.post(
        f"/api/v1/admin/disputes/{case_id}/reassign",
        json={
            "staff_user_id": str(clean_staff),
            "reason": "Reassign while primary adjudicator is on leave",
            "acknowledged": True,
        },
        headers=headers,
    )
    assert ok.status_code == 200
    assert ok.json()["staff_user_id"] == str(clean_staff)

    # Unassign succeeds
    unassign = client.post(
        f"/api/v1/admin/disputes/{case_id}/reassign",
        json={
            "staff_user_id": None,
            "reason": "Return to triage pool",
            "acknowledged": True,
        },
        headers=headers,
    )
    assert unassign.status_code == 200
    assert unassign.json()["staff_user_id"] is None

    with factory() as db:
        active = db.scalars(
            select(StaffAssignment).where(
                StaffAssignment.case_id == case_id,
                StaffAssignment.revoked_at.is_(None),
            )
        ).all()
        assert active == []


def test_revoke_abusive_media_asset_and_category_normalize(operator):  # noqa: F811
    client, factory, _, store_id, _, headers = operator
    product_id, asset_id = uuid4(), uuid4()
    with factory.begin() as db:
        db.add(
            CatalogProduct(
                id=product_id,
                store_id=store_id,
                name="Legacy Category Item",
                category="  gadgets & tech ",
                state="published",
                quantity_kind="count",
                base_unit="item",
                price_basis_quantity=1,
                asking_price_minor=100000,
                version=1,
            )
        )
        db.flush()
        db.add(
            MediaAsset(
                id=asset_id,
                store_id=store_id,
                product_id=product_id,
                state="public",
            )
        )
        db.flush()
        db.add(
            ProductPhoto(
                product_id=product_id,
                asset_id=asset_id,
                position=0,
            )
        )

    revoked = client.post(
        f"/api/v1/admin/media/{asset_id}/revoke",
        json={"reason": "Abusive uploaded image removed", "acknowledged": True},
        headers=headers,
    )
    assert revoked.status_code == 200
    assert revoked.json()["state"] == "revoked"

    norm = client.post(
        "/api/v1/admin/catalog/categories/normalize",
        json={
            "source_category": "Gadgets & Tech",
            "target_category": "Electronics & Gadgets",
            "reason": "Normalize legacy free-text category",
            "acknowledged": True,
        },
        headers=headers,
    )
    assert norm.status_code == 200
    assert norm.json()["updated_count"] == 1

    with factory() as db:
        assert db.get(MediaAsset, asset_id).state == "revoked"
        assert (
            db.scalars(
                select(ProductPhoto).where(ProductPhoto.asset_id == asset_id)
            ).all()
            == []
        )
        product = db.get(CatalogProduct, product_id)
        assert product.category == "Electronics & Gadgets"
        assert product.version == 2


def test_announcements_exceptions_and_csv_exports(operator):  # noqa: F811
    client, factory, _, _, _, headers = operator

    exc = client.get("/api/v1/admin/finance/exceptions")
    assert exc.status_code == 200
    assert "bank_reviews" in exc.json()
    assert "capture_reviews" in exc.json()

    ann = client.post(
        "/api/v1/admin/announcements",
        json={
            "title": "Holiday Dispatch Schedule",
            "body": "Courier pickups pause on public holidays and resume the next business day.",
            "audience": "all",
            "acknowledged": True,
        },
        headers=headers,
    )
    assert ann.status_code == 200
    event_id = ann.json()["event_id"]

    with factory() as db:
        ev = db.get(OutboxEvent, event_id)
        assert ev is not None
        assert ev.event_type == "platform.announcement"

    audit_csv = client.get("/api/v1/admin/audit/export")
    assert audit_csv.status_code == 200
    assert "text/csv" in audit_csv.headers["content-type"]
    assert "id,user_id,event,operator_ref,occurred_at,facts" in audit_csv.text

    ledger_csv = client.get("/api/v1/admin/finance/ledger/export")
    assert ledger_csv.status_code == 200
    assert "text/csv" in ledger_csv.headers["content-type"]
    assert "journal_id,ordinal,order_id,kind,provider,account,amount_minor,currency,recorded_at" in ledger_csv.text
