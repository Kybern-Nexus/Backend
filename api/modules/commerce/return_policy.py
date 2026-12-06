"""Merchant change-of-mind promises frozen before purchase; fault remedies survive."""

from datetime import timedelta
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from api.infrastructure.jobs.models import utcnow
from api.modules.catalog.service import owned_store
from api.v1.app.store.models.store_model import Store

from .after_sales_models import ReturnPolicyVersion
from .ledger import digest
from .service import reject


class Terms(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    change_of_mind_enabled: bool = Field(default=False, strict=True)
    window_days: int = Field(default=7, strict=True, ge=1, le=30)
    require_unused: bool = Field(default=True, strict=True)
    require_unopened: bool = Field(default=True, strict=True)
    buyer_pays_return: bool = Field(default=True, strict=True)
    instructions: str = Field(default="", max_length=1000)


class Update(Terms):
    client_id: UUID
    expected_revision: int = Field(strict=True, ge=0)


def snapshot(db, store_id):
    row = db.scalar(
        select(ReturnPolicyVersion)
        .where(ReturnPolicyVersion.store_id == store_id)
        .order_by(ReturnPolicyVersion.revision.desc())
        .limit(1)
    )
    return {
        "revision": row.revision if row else 0,
        "refund_fees": {
            "policy": "voluntary-refund-retained-fees-v2",
            "provider_rate_basis_points": 200,
            "standard_commission_basis_points": 500,
            "commission_retained_only_if_collected": True,
            "destination": "buyer_wallet",
            "bank_minimum_net_minor": 100000,
            "bank_fee_separate": True,
        },
        "terms": row.terms if row else Terms().model_dump(),
        "fault_remedies_preserved": True,
        "opened_or_perishable_food_change_of_mind": False,
    }


def update(db, user, body, *, now=None):
    store = owned_store(db, user)
    db.scalar(select(Store).where(Store.id == store.id).with_for_update())
    hashed = digest(body.model_dump(mode="json"))
    old = db.scalar(
        select(ReturnPolicyVersion).where(
            ReturnPolicyVersion.store_id == store.id,
            ReturnPolicyVersion.client_id == body.client_id,
        )
    )
    if old:
        if old.fingerprint != hashed:
            reject("This return-policy command changed")
        return snapshot(db, store.id)
    current = snapshot(db, store.id)
    if current["revision"] != body.expected_revision:
        reject("Your return policy changed. Review it before saving.")
    row = ReturnPolicyVersion(
        store_id=store.id,
        actor_id=user.id,
        revision=current["revision"] + 1,
        client_id=body.client_id,
        fingerprint=hashed,
        terms=body.model_dump(exclude={"client_id", "expected_revision"}),
        created_at=now or utcnow(),
    )
    db.add(row)
    db.flush()
    return snapshot(db, store.id)


def eligibility(db, order, *, now=None):
    from .receipts import receipt_evidence

    policy = order.snapshot.get("return_policy")
    proof = receipt_evidence(db, order.id)
    due = (
        proof.occurred_at + timedelta(days=policy["terms"]["window_days"])
        if proof and policy
        else None
    )
    return {
        "available": bool(
            policy
            and policy["terms"]["change_of_mind_enabled"]
            and due
            and (now or utcnow()) < due
        ),
        "policy": policy,
        "due_at": due,
    }


def check_claim(db, order, declaration, now):
    e = eligibility(db, order, now=now)
    if not e["available"] or declaration is None:
        reject("Change-of-mind returns are unavailable under this purchase’s policy")
    t = e["policy"]["terms"]
    if (
        declaration.perishable_food
        or (declaration.food and declaration.opened)
        or (t["require_unopened"] and declaration.opened)
        or (t["require_unused"] and declaration.used)
    ):
        reject("The item does not meet the disclosed change-of-mind return conditions")
