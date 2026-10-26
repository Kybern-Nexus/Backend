"""Transactional, one-time activation and private read-only benefit status."""

from datetime import timedelta
from hashlib import sha256
from fastapi import HTTPException
from pydantic import EmailStr, TypeAdapter
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from api.infrastructure.jobs.models import utcnow
from api.v1.app.enums.enums import RoleType, StoreStatus
from api.v1.app.user.models.user_model import User
from api.modules.catalog.models import CatalogProduct
from .benefit_models import WaitlistEntry, MerchantActivation

POLICY = "waitlist-30days-first-open-v1"


def email_digest(email):
    # Stored account emails are already owned/verified by identity. Hash without
    # revalidating legacy syntax on a catalog mutation; ingestion validates below.
    normalized = email.strip().lower()
    return sha256(normalized.encode()).hexdigest()


def record_waitlist_entry(db, *, email, joined_at, source_ref):
    """Privileged operator ingestion only. No public HTTP writer or backfill."""
    if joined_at.tzinfo is None or joined_at > utcnow():
        raise ValueError("Waitlist source needs an aware, nonfuture join timestamp")
    if (
        not isinstance(source_ref, str)
        or not source_ref.strip()
        or len(source_ref) > 250
    ):
        raise ValueError("A bounded durable source reference is required")
    key = email_digest(str(TypeAdapter(EmailStr).validate_python(email)))
    db.execute(
        insert(WaitlistEntry)
        .values(email_digest=key, joined_at=joined_at, source_ref=source_ref)
        .on_conflict_do_nothing()
    )
    row = db.get(WaitlistEntry, key)
    if row.joined_at != joined_at or row.source_ref != source_ref:
        raise ValueError("Waitlist provenance already exists with different facts")
    return row


def record_first_activation(db, store):
    """Call in the catalog/store mutation transaction after validated publication.

    Store locks precede product locks in catalog writers. Unique actor insertion
    serializes simultaneous publications without taking the locks in reverse.
    Never call this from GET/status/checkout reads or infer creation-time history.
    """
    if (
        store.deleted_at
        or store.store_status != StoreStatus.ACTIVE
        or not store.accepting_orders
    ):
        return
    user = db.get(User, store.owner_id)
    if (
        not user
        or user.deleted_at
        or not user.is_active
        or not user.email_verified
        or user.role != RoleType.MERCHANT
    ):
        return
    if not db.scalar(
        select(CatalogProduct.id)
        .where(CatalogProduct.store_id == store.id, CatalogProduct.state == "published")
        .limit(1)
    ):
        return
    now = utcnow()
    inserted = db.execute(
        insert(MerchantActivation)
        .values(
            merchant_id=user.id,
            store_id=store.id,
            activated_at=now,
            historical_unknown=False,
        )
        .on_conflict_do_nothing()
        .returning(MerchantActivation.merchant_id)
    ).scalar_one_or_none()
    if inserted is None:
        return
    entry = db.scalar(
        select(WaitlistEntry)
        .where(WaitlistEntry.email_digest == email_digest(user.email))
        .with_for_update()
    )
    if entry and entry.joined_at <= now and entry.claimed_by in {None, user.id}:
        entry.claimed_by = user.id
        row = db.get(MerchantActivation, user.id)
        row.waitlist_digest = entry.email_digest
    db.flush()


def merchant_status(db, user_id, *, at=None):
    user = db.get(User, user_id)
    if (
        not user
        or user.deleted_at
        or not user.is_active
        or not user.email_verified
        or user.role != RoleType.MERCHANT
    ):
        raise HTTPException(403, "An active verified merchant account is required")
    now = at or utcnow()
    if now.tzinfo is None:
        raise ValueError("An aware policy evaluation timestamp is required")
    row = db.get(MerchantActivation, user.id)
    matched = db.get(WaitlistEntry, email_digest(user.email))
    result = {
        "policy": POLICY,
        "standard_commission_basis_points": 300,
        "activated_at": row.activated_at if row else None,
        "waiver_ends_at": None,
        "waiver_active": False,
        "billing_enabled": False,
    }
    if row and row.historical_unknown:
        return {**result, "status": "activation_history_requires_review"}
    if not row:
        return {
            **result,
            "status": "eligible_awaiting_activation"
            if matched and matched.claimed_by in {None, user.id}
            else "not_on_verified_waitlist",
        }
    if not row.waitlist_digest:
        # Later imports do not silently create benefits on a historical event.
        return {
            **result,
            "status": "eligibility_requires_review"
            if matched
            and matched.claimed_by is None
            and matched.joined_at <= row.activated_at
            else "not_eligible",
        }
    ends = row.activated_at + timedelta(days=30)
    active = row.activated_at <= now < ends
    return {
        **result,
        "waiver_ends_at": ends,
        "waiver_active": active,
        "status": "waiver_active" if active else "waiver_expired",
    }
