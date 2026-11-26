"""Cookie/CSRF-owned after-sales controls; no client-provided financial facts."""

from datetime import timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.infrastructure.identity.http import PRIVATE, check_csrf, current_user
from api.infrastructure.identity.limiting import BrowserRateLimit
from api.infrastructure.jobs.models import utcnow
from api.modules.catalog.service import owned_store
from api.v1.app.enums.enums import StoreStatus
from api.v1.app.store.models.store_model import Store
from api.v1.database.db import SessionLocal, get_db

from . import (
    disputes,
    refund_bank,
    refund_execution,
    refund_fees,
    refund_plans,
    return_policy,
)
from .after_sales_models import (
    AfterSaleSettlement,
    RefundOperation,
    RefundPreparation,
    RefundStockOutcome,
    ReturnCompletion,
)
from .after_sales_settlement import stock
from .ledger_models import LedgerItem
from .service import reject

router = APIRouter(prefix="/api/v1/commerce", tags=["Returns and refunds"])
resolution_limit = BrowserRateLimit(times=6, minutes=1)


def recent(request):
    session = request.state.browser_session
    age = utcnow() - session.authenticated_at
    if not timedelta(0) <= age <= timedelta(minutes=15):
        reject("Sign in again before adding or confirming refund bank details", 403)


@router.get("/return-policy/merchant")
def merchant_policy(
    response: Response, user=Depends(current_user), db: Session = Depends(get_db)
):
    response.headers.update(PRIVATE)
    store = owned_store(db, user)
    return return_policy.snapshot(db, store.id)


@router.put("/return-policy/merchant")
def update_policy(
    body: return_policy.Update,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    value = return_policy.update(db, user, body)
    db.commit()
    response.headers.update(PRIVATE)
    return value


@router.get("/return-policy/stores/{store_id}")
def public_policy(store_id: UUID, response: Response, db: Session = Depends(get_db)):
    store = db.get(Store, store_id)
    if not store or store.deleted_at or store.store_status != StoreStatus.ACTIVE:
        reject("Store unavailable", 404)
    response.headers.update(PRIVATE)
    return return_policy.snapshot(db, store.id)


def overview(db, user, order_id):
    order, _ = disputes.access(db, user, order_id)
    buyer = user.id == order.buyer_id
    try:
        profile = refund_bank.provider(db, order)
    except Exception:
        profile = None
    account = refund_bank.latest(db, order.id, user.id) if buyer else None
    payments = list(
        db.scalars(
            select(RefundOperation)
            .where(RefundOperation.order_id == order.id)
            .order_by(RefundOperation.created_at.desc(), RefundOperation.id.desc())
        )
    )
    facts = list(
        db.scalars(
            select(AfterSaleSettlement)
            .where(AfterSaleSettlement.order_id == order.id)
            .order_by(AfterSaleSettlement.settled_at)
        )
    )
    inventory = []
    for fact in facts:
        if fact.outcome != "refunded" or fact.quantity <= 0:
            continue
        item = db.get(LedgerItem, fact.item_id)
        selection = item.terms["selection"]
        outcome = db.scalar(
            select(RefundStockOutcome).where(
                RefundStockOutcome.settlement_id == fact.id
            )
        )
        physical = fact.source_kind == "cancellation" or db.scalar(
            select(ReturnCompletion.id).where(
                ReturnCompletion.case_id == fact.source_id,
                ReturnCompletion.item_id == item.id,
            )
        )
        inventory.append(
            {
                "id": str(fact.id),
                "product_name": selection["product_name"],
                "variant_name": selection["variant_name"],
                "quantity": str(fact.quantity),
                "unit_name": selection["unit_name"],
                "disposition": outcome.disposition if outcome else None,
                "can_assess": bool(not buyer and not outcome and physical),
            }
        )
    work = db.get(RefundPreparation, order.id)
    sources = refund_plans.all_sources(db, order)
    for source in sources:
        source["fee_confirmation_required"] = bool(
            source.get("deductions_minor")
            and not refund_fees.acknowledged(db, order, source)
        )
    public_fields = {
        "item_id",
        "product_name",
        "variant_name",
        "unit_name",
        "refund_quantity",
        "purchased_quantity",
        "reason",
        "merchandise_minor",
        "delivery_minor",
        "buyer_tax_minor",
        "amount_minor",
        "store_credit_restore_minor",
        "gross_minor",
        "retained_provider_fee_minor",
        "retained_commission_minor",
    }
    if not buyer:
        public_fields.add("commission_reversal_minor")
    for source in sources:
        source["items"] = [
            {k: v for k, v in line.items() if k in public_fields}
            for line in source["items"]
        ]
    operations = [refund_execution.dto(r) for r in payments]
    for operation in operations:
        operation["items"] = [
            {k: v for k, v in line.items() if k in public_fields}
            for line in operation["items"]
        ]
        if buyer:
            operation.pop("fee_minor", None)
    from sqlalchemy import func

    from api.modules.buyer_wallet.models import WalletRefund
    from api.v1.utils.config import settings

    from .store_credit import refund_status
    from api.modules.buyer_wallet.funding import cash as funded_cash
    from .store_credit_models import StoreCredit

    wallet_refunds = list(
        db.scalars(
            select(WalletRefund)
            .where(WalletRefund.order_id == order.id)
            .order_by(WalletRefund.created_at)
        )
    )
    restored_credit = int(
        db.scalar(
            select(func.coalesce(func.sum(StoreCredit.amount_minor), 0))
            .join(
                AfterSaleSettlement, StoreCredit.settlement_id == AfterSaleSettlement.id
            )
            .where(AfterSaleSettlement.order_id == order.id)
        )
        or 0
    )
    return {
        "store_credit_restored_minor": restored_credit,
        "wallet_refunds": [
            {
                "reference": r.reference,
                "state": r.state,
                "expected_minor": r.expected_minor,
                "credited_minor": r.credited_minor + funded_cash(db, r.id),
                **refund_status(db, r),
            }
            for r in wallet_refunds
        ],
        "wallet_refunds_available": bool(
            settings.PAYLUK_STAGING_BUYER_WALLET_ENABLED
            and (profile == "payluk" or wallet_refunds)
        ),
        "sources": sources,
        "operations": operations,
        "bank_verification_available": bool(buyer and profile in refund_bank.ADAPTERS),
        "financial_processing_available": bool(profile in refund_execution.ADAPTERS),
        "bank": refund_bank.dto(account) if account else None,
        "preparation_state": work.state if work else None,
        "stock_outcomes": inventory,
    }


@router.get("/orders/{order_id}/refunds")
def refund_overview(
    order_id: UUID,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    response.headers.update(PRIVATE)
    return overview(db, user, order_id)


@router.get("/orders/{order_id}/refund-bank/banks")
async def banks(
    order_id: UUID,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    recent(request)
    db.commit()
    value = await refund_bank.directory(SessionLocal, user.id, order_id)
    response.headers.update(PRIVATE)
    return {"banks": value}


@router.post(
    "/orders/{order_id}/refund-bank/resolve", dependencies=[Depends(resolution_limit)]
)
async def resolve_bank(
    order_id: UUID,
    body: refund_bank.Resolve,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    recent(request)
    check_csrf(request, db)
    buyer = user.id
    db.commit()
    value = await refund_bank.resolve(SessionLocal, buyer, order_id, body)
    response.headers.update(PRIVATE)
    return value


@router.post("/orders/{order_id}/refund-bank/confirm")
def confirm_bank(
    order_id: UUID,
    body: refund_bank.Confirm,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    recent(request)
    value = refund_bank.confirm(db, user.id, order_id, body)
    refund_execution.enqueue(db, order_id, body.resolution_id)
    db.commit()
    response.headers.update(PRIVATE)
    return value


class Prepare(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: UUID


@router.post("/orders/{order_id}/refunds/process")
def process_refunds(
    order_id: UUID,
    body: Prepare,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    order, _ = disputes.access(db, user, order_id, lock=True)
    refund_execution.enqueue(db, order.id, body.client_id)
    db.commit()
    response.headers.update(PRIVATE)
    return {"recorded": True, "refund_completed": False}


@router.post("/orders/{order_id}/refunds/{reference}/confirm-withdrawal")
def confirm_withdrawal(
    order_id: UUID,
    reference: str,
    body: refund_execution.ConfirmWithdrawal,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    recent(request)
    check_csrf(request, db)
    value = refund_execution.confirm_withdrawal(db, user.id, order_id, reference, body)
    db.commit()
    response.headers.update(PRIVATE)
    return value


class Stock(Prepare):
    disposition: Literal["restock", "do_not_restock"]
    resalable: bool = Field(strict=True)


@router.post("/orders/{order_id}/refund-stock/{settlement_id}")
def stock_outcome(
    order_id: UUID,
    settlement_id: UUID,
    body: Stock,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    disputes.access(db, user, order_id, lock=True)
    fact = db.get(AfterSaleSettlement, settlement_id)
    if not fact or fact.order_id != order_id:
        reject("Stock outcome unavailable", 404)
    value = stock(
        db, user.id, settlement_id, body.client_id, body.disposition, body.resalable
    )
    db.commit()
    response.headers.update(PRIVATE)
    return value


class ConfirmRefundFees(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_kind: Literal["dispute", "cancellation"]
    source_id: UUID
    version: UUID
    acknowledged: bool = Field(strict=True)


@router.post(
    "/orders/{order_id}/refunds/confirm-fees", dependencies=[Depends(resolution_limit)]
)
def confirm_refund_fees(
    order_id: UUID,
    body: ConfirmRefundFees,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    order, _ = disputes.access(db, user, order_id)
    # Serialize with payment, settlement and refund preparation.
    from .order_models import CheckoutOrder

    db.scalar(
        select(CheckoutOrder).where(CheckoutOrder.id == order.id).with_for_update()
    )
    if user.id != order.buyer_id:
        reject("Only the buyer can accept refund deductions", 403)
    plan = refund_plans.scope(db, order, body.source_kind, body.source_id)
    if not body.acknowledged or str(body.version) != plan["version"]:
        reject("Refund amounts changed. Review the current breakdown", 409)
    refund_fees.consent(db, order, plan)
    refund_execution.enqueue(db, order.id, body.version)
    db.commit()
    response.headers.update(PRIVATE)
    return {"confirmed": True, "version": plan["version"]}
