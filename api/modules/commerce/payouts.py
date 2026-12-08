"""Internal verified payout contracts. No public activation, bank data or network I/O.

A request earmarks gross seller proceeds, including a confirmed provider fee.
Only canonical provider observations settle or return money; unknown never resends.
"""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4, uuid5

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert

from api.infrastructure.jobs.models import utcnow
from api.modules.catalog.observability import observed
from api.modules.catalog.precision import MAX_MONEY
from api.v1.app.store.models.store_model import Store
from api.v1.utils.config import settings

from . import ledger, shipments
from .allocation import allocate_delivery
from .fulfilment import merchant_store
from .ledger_models import LedgerEntry, LedgerItem
from .order_models import CheckoutOrder
from .payment_models import PaymentAttempt
from .payout_models import (
    EligibilityAttestation,
    PayoutAllocation,
    PayoutConflict,
    PayoutReceipt,
    PayoutRequest,
)
from .service import reject

Money = Annotated[int, Field(strict=True, ge=0, le=MAX_MONEY)]
PositiveMoney = Annotated[int, Field(strict=True, gt=0, le=MAX_MONEY)]
Provider = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_-]{0,59}$")]
Beneficiary = Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9:_-]{2,199}$")]


class Internal(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class TrustedEligibility(Internal):
    """Server-attested facts under an explicit provider policy, never an HTTP body."""

    store_id: UUID
    provider: Provider
    beneficiary_token: Beneficiary
    event_id: str = Field(min_length=1, max_length=200)
    observed_at: AwareDatetime
    expires_at: AwareDatetime
    kyc_verified: Annotated[bool, Field(strict=True)]
    bank_verified: Annotated[bool, Field(strict=True)]
    revoked: Annotated[bool, Field(strict=True)] = False
    eligibility_policy: Literal["identity_and_bank_v1", "payluk_bank_resolution_v1"] = (
        "identity_and_bank_v1"
    )

    @model_validator(mode="after")
    def window(self):
        if self.expires_at <= self.observed_at:
            raise ValueError("Eligibility expiry must follow the observation")
        if self.eligibility_policy == "payluk_bank_resolution_v1" and (
            self.provider != "payluk" or self.kyc_verified
        ):
            raise ValueError(
                "Bank-resolution policy does not attest identity verification"
            )
        return self


class TrustedPayoutQuote(Internal):
    store_id: UUID
    provider: Provider
    beneficiary_token: Beneficiary
    quote_id: str = Field(min_length=1, max_length=100)
    amount_minor: PositiveMoney
    fee_minor: Money
    bank_net_minor: PositiveMoney
    min_amount_minor: PositiveMoney
    max_amount_minor: PositiveMoney
    currency: Literal["NGN"] = "NGN"
    issued_at: AwareDatetime
    expires_at: AwareDatetime

    @model_validator(mode="after")
    def exact(self):
        if (
            self.amount_minor != self.fee_minor + self.bank_net_minor
            or not self.min_amount_minor <= self.amount_minor <= self.max_amount_minor
        ):
            raise ValueError(
                "Confirmed gross, fee, bank net and provider limits must agree"
            )
        if self.expires_at <= self.issued_at:
            raise ValueError("Quote expiry must follow its issue time")
        return self


class Request(Internal):
    client_id: UUID
    amount_minor: PositiveMoney


class TrustedPayoutObservation(Internal):
    provider: Provider
    reference: str = Field(min_length=1, max_length=80)
    event_id: str = Field(min_length=1, max_length=200)
    operation_id: str = Field(min_length=1, max_length=100)
    outcome: Literal["pending", "succeeded", "failed", "reversed"]
    amount_minor: PositiveMoney
    fee_minor: Money
    bank_net_minor: PositiveMoney
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    beneficiary_token: Beneficiary
    observed_at: AwareDatetime
    returned_minor: Money | None = None


def instant(now=None):
    now = now or utcnow()
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("Aware payout timestamps required")
    return now


def gate(db, store_id):
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:scope,0))"),
        {"scope": "payout-store:" + str(store_id)},
    )


@observed("payout.eligibility")
def attest(db, fact: TrustedEligibility, *, now=None):
    now = instant(now)
    gate(db, fact.store_id)
    if not db.get(Store, fact.store_id):
        reject("Store unavailable", 404)
    value = fact.model_dump(mode="json")
    if fact.eligibility_policy == "identity_and_bank_v1":
        # Preserve replay fingerprints for existing generic identity attestations.
        value.pop("eligibility_policy")
    fingerprint = ledger.digest(value)
    old = db.scalar(
        select(EligibilityAttestation).where(
            EligibilityAttestation.provider == fact.provider,
            EligibilityAttestation.event_id == fact.event_id,
        )
    )
    if old:
        if old.fingerprint != fingerprint:
            reject("Conflicting eligibility attestation")
        return old
    if fact.observed_at > now:
        reject("Eligibility observation cannot be in the future")
    latest = db.scalar(
        select(EligibilityAttestation)
        .where(
            EligibilityAttestation.store_id == fact.store_id,
            EligibilityAttestation.provider == fact.provider,
        )
        .order_by(EligibilityAttestation.observed_at.desc())
        .limit(1)
    )
    if latest and latest.observed_at >= fact.observed_at:
        reject("Eligibility observation is stale")
    row = EligibilityAttestation(
        store_id=fact.store_id,
        provider=fact.provider,
        beneficiary_token=fact.beneficiary_token,
        event_id=fact.event_id,
        fingerprint=fingerprint,
        observed_at=fact.observed_at,
        expires_at=fact.expires_at,
        facts=value,
        recorded_at=now,
    )
    db.add(row)
    db.flush()
    return row


def eligibility(db, store_id, provider, beneficiary_token, *, now=None):
    now = instant(now)
    row = db.scalar(
        select(EligibilityAttestation)
        .where(
            EligibilityAttestation.store_id == store_id,
            EligibilityAttestation.provider == provider,
        )
        .order_by(EligibilityAttestation.observed_at.desc())
        .limit(1)
    )
    return (
        row
        if row
        and row.beneficiary_token == beneficiary_token
        and row.observed_at <= now < row.expires_at
        and (
            row.facts.get("eligibility_policy") == "payluk_bank_resolution_v1"
            and row.facts.get("kyc_verified") is False
            if provider == "payluk"
            else row.facts.get("eligibility_policy", "identity_and_bank_v1")
            == "identity_and_bank_v1"
            and row.facts.get("kyc_verified") is True
        )
        and row.facts["bank_verified"]
        and not row.facts["revoked"]
        else None
    )


def dto(row):
    return {
        "id": str(row.id),
        "reference": row.reference,
        "provider": row.provider,
        "state": row.state,
        "amount_minor": row.amount_minor,
        "fee_minor": row.fee_minor,
        "bank_net_minor": row.bank_net_minor,
        "currency": row.currency,
        "created_at": row.created_at,
        "reconciliation_required": row.reconciliation_required,
        "restoration_pending": row.state == "failed" and row.restored_at is None,
        "returned_minor": row.returned_minor,
        "withdrawals_enabled": False,
        "custody_provider_verified": False,
    }


def lock_items(db, item_ids):
    """Store gate precedes sorted order locks, then sorted item locks everywhere."""
    stubs = list(db.scalars(select(LedgerItem).where(LedgerItem.id.in_(item_ids))))
    orders = {}
    for ident in sorted({item.order_id for item in stubs}, key=str):
        orders[ident] = db.scalar(
            select(CheckoutOrder)
            .where(CheckoutOrder.id == ident)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    items = list(
        db.scalars(
            select(LedgerItem)
            .where(LedgerItem.id.in_(item_ids))
            .order_by(LedgerItem.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    )
    return orders, items


def reservations(db, row):
    return list(
        db.scalars(
            select(PayoutAllocation)
            .where(PayoutAllocation.payout_id == row.id)
            .order_by(PayoutAllocation.item_id)
        )
    )


@observed("payout.reserve")
def request(
    db,
    user,
    command: Request,
    quote: TrustedPayoutQuote,
    *,
    now=None,
    provider_reference=None,
):
    now = instant(now)
    store = merchant_store(db, user)
    gate(db, store.id)
    payload = {
        "request": command.model_dump(mode="json"),
        "quote": quote.model_dump(mode="json"),
    }
    fingerprint = ledger.digest(payload)
    old = db.scalar(
        select(PayoutRequest).where(
            PayoutRequest.store_id == store.id,
            PayoutRequest.client_id == command.client_id,
        )
    )
    if old:
        if old.fingerprint != fingerprint:
            reject("This payout command changed")
        return dto(old)
    if unresolved_store(db, store.id):
        reject("Resolve payout reconciliation before another withdrawal")
    if (
        quote.store_id != store.id
        or quote.amount_minor != command.amount_minor
        or not quote.issued_at <= now < quote.expires_at
    ):
        reject("A current matching provider payout quote is required")
    verified = eligibility(
        db, store.id, quote.provider, quote.beneficiary_token, now=now
    )
    if not verified:
        reject(
            "Current payout policy and confirmed beneficiary eligibility are required"
        )
    # Keep materialization bounded. Lock only the prefix actually needed; a
    # small withdrawal must not lock every paid order in a large store.
    available = (
        select(
            LedgerEntry.item_id, (-func.sum(LedgerEntry.amount_minor)).label("balance")
        )
        .join(LedgerItem, LedgerItem.id == LedgerEntry.item_id)
        .join(CheckoutOrder, CheckoutOrder.id == LedgerItem.order_id)
        .join(PaymentAttempt, PaymentAttempt.id == LedgerItem.attempt_id)
        .where(
            LedgerEntry.account == "seller_available",
            CheckoutOrder.store_id == store.id,
            PaymentAttempt.provider == quote.provider,
        )
        .group_by(LedgerEntry.item_id)
        .having(func.sum(LedgerEntry.amount_minor) < 0)
        .subquery()
    )
    limit = settings.PAYOUT_MAX_ALLOCATION_ITEMS
    candidates = list(
        db.execute(
            select(LedgerItem.id, available.c.balance)
            .join(available, available.c.item_id == LedgerItem.id)
            .join(CheckoutOrder, CheckoutOrder.id == LedgerItem.order_id)
            .join(PaymentAttempt, PaymentAttempt.id == LedgerItem.attempt_id)
            .where(
                CheckoutOrder.store_id == store.id,
                PaymentAttempt.provider == quote.provider,
            )
            .order_by(LedgerItem.order_id, LedgerItem.id)
            .limit(limit + 1)
        )
    )
    selections, remaining, offset = [], command.amount_minor, 0
    while remaining and offset < min(limit, len(candidates)):
        prefix, estimated = [], 0
        while offset < min(limit, len(candidates)) and estimated < remaining:
            ident, balance = candidates[offset]
            prefix.append(ident)
            estimated += int(balance)
            offset += 1
        orders, items = lock_items(db, prefix)
        for item in items:
            balances = ledger.item_balances(db, item.id)
            if balances["seller_available"] <= 0 or not shipments.paid_scope(
                db, orders[item.order_id]
            ):
                continue
            amount = min(remaining, balances["seller_available"])
            selections.append((item, amount))
            remaining -= amount
            if not remaining:
                break
    if remaining and len(candidates) > limit:
        reject(
            "This amount spans too many proceeds entries for one request. Request a smaller amount or contact support."
        )
    if remaining:
        reject("Insufficient eligible available proceeds")
    if provider_reference is not None:
        quote_prefix = "payluk:quote:"
        if (
            quote.provider != "payluk"
            or not quote.quote_id.startswith(quote_prefix)
            or provider_reference
            != "mpq-" + UUID(quote.quote_id[len(quote_prefix) :]).hex
        ):
            reject("Provider payout intent does not match the quote")
    ident = uuid4()
    row = PayoutRequest(
        id=ident,
        store_id=store.id,
        client_id=command.client_id,
        provider=quote.provider,
        reference=provider_reference or "mpo-" + ident.hex,
        beneficiary_token=quote.beneficiary_token,
        eligibility_id=verified.id,
        fingerprint=fingerprint,
        quote=quote.model_dump(mode="json"),
        amount_minor=command.amount_minor,
        fee_minor=quote.fee_minor,
        bank_net_minor=quote.bank_net_minor,
        currency=quote.currency,
        state="requested",
        created_at=now,
        reconciliation_required=False,
    )
    db.add(row)
    db.flush()
    for item, amount in selections:
        db.add(PayoutAllocation(payout_id=row.id, item_id=item.id, amount_minor=amount))
        ledger.transfer(
            db,
            store.id,
            item.id,
            ledger.ProceedsTransfer(
                operation_id=uuid5(row.id, "reserve:" + str(item.id)),
                authority_id=str(row.id),
                authority_kind="payout_requested",
                source="seller_available",
                target="seller_processing",
                amount_minor=amount,
            ),
            now=now,
        )
    from api.infrastructure.jobs.service import enqueue

    enqueue(db, "commerce.payout.execute", {"payout_id": row.id}, now=now)
    db.flush()
    return dto(row)


def locked_request(db, payout_id):
    stub = db.get(PayoutRequest, payout_id)
    if not stub:
        reject("Payout unavailable", 404)
    gate(db, stub.store_id)
    row = db.scalar(
        select(PayoutRequest)
        .where(PayoutRequest.id == payout_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    links = reservations(db, row)
    orders, items = lock_items(db, [link.item_id for link in links])
    return row, links, orders, {item.id: item for item in items}


def submission_context(db, payout_id):
    row = db.get(PayoutRequest, payout_id)
    if not row:
        reject("Payout unavailable", 404)
    return {
        "id": str(row.id),
        "state": row.state,
        "provider": row.provider,
        "reference": row.reference,
        "beneficiary_token": row.beneficiary_token,
        "amount_minor": row.amount_minor,
        "fee_minor": row.fee_minor,
        "bank_net_minor": row.bank_net_minor,
        "currency": row.currency,
        "external_operation_id": row.external_operation_id,
        "reconciliation_required": row.reconciliation_required,
    }


def unresolved_store(db, store_id, *, excluding_finance_case=None):
    from .commission_safety import pending as commission_pending

    if commission_pending(db, store_id=store_id):
        return True

    from .seller_obligations import blocks_payout

    if blocks_payout(db, store_id):
        return True

    from .after_sales_models import AfterSaleSettlement, RefundOperation
    from .dispute_models import DisputeCase

    for case in db.scalars(
        select(DisputeCase).where(
            DisputeCase.store_id == store_id,
            DisputeCase.financial_review_required.is_(True),
        )
    ):
        from .refund_supplements import covers_case_shortfall

        if not covers_case_shortfall(db, case) and not db.scalar(
            select(AfterSaleSettlement.id).where(
                AfterSaleSettlement.source_kind == "dispute",
                AfterSaleSettlement.source_id == case.id,
            )
        ):
            return True
    if db.scalar(
        select(RefundOperation.id)
        .join(CheckoutOrder, CheckoutOrder.id == RefundOperation.order_id)
        .where(
            CheckoutOrder.store_id == store_id, RefundOperation.state == "needs_review"
        )
        .limit(1)
    ):
        return True
    from .orchestration_models import FinanceCase

    payout = db.scalar(
        select(PayoutRequest.id)
        .where(
            PayoutRequest.store_id == store_id,
            PayoutRequest.reconciliation_required.is_(True),
        )
        .limit(1)
    )
    if payout:
        return True
    return bool(
        db.scalar(
            select(FinanceCase.id)
            .where(
                FinanceCase.store_id == store_id,
                FinanceCase.financial_hold.is_(True),
                True
                if excluding_finance_case is None
                else FinanceCase.id != excluding_finance_case,
            )
            .limit(1)
        )
    )


@observed("payout.claim")
def claim_submission(db, payout_id, *, now=None):
    now = instant(now)
    row, links, orders, items = locked_request(db, payout_id)
    if row.state != "requested" or unresolved_store(db, row.store_id):
        return False
    if now < row.created_at or now >= datetime.fromisoformat(row.quote["expires_at"]):
        row.state = "failed"
        restore_failed(db, row, links, orders, items, now)
        db.flush()
        return False
    if (
        not eligibility(db, row.store_id, row.provider, row.beneficiary_token, now=now)
        or not complete_scope(row, links, orders, items)
        or not all(shipments.paid_scope(db, order) for order in orders.values())
    ):
        row.state = "failed"
        restore_failed(db, row, links, orders, items, now)
        db.flush()
        return False
    row.state, row.submitted_at = "submitting", now
    db.flush()
    return True


def complete_scope(row, links, orders, items):
    return (
        bool(links)
        and sum(link.amount_minor for link in links) == row.amount_minor
        and len(items) == len(links)
        and all(
            orders[item.order_id].store_id == row.store_id for item in items.values()
        )
    )


def mark_unknown(db, payout_id):
    row, _, _, _ = locked_request(db, payout_id)
    if row.state in {"submitting", "pending", "unknown"}:
        row.state = "unknown"
        db.flush()
    return dto(row)


def restore_failed(db, row, links, orders, items, now):
    if row.restored_at or row.reconciliation_required:
        return
    if not complete_scope(row, links, orders, items) or not all(
        shipments.paid_scope(db, order) for order in orders.values()
    ):
        return
    for link in links:
        if (
            ledger.item_balances(db, link.item_id)["seller_processing"]
            < link.amount_minor
        ):
            row.reconciliation_required = True
            return
    if row.external_operation_id and row.returned_minor is None:
        return
    returned = row.amount_minor if row.returned_minor is None else row.returned_minor
    if returned < row.amount_minor:
        shares = allocate_delivery(
            returned, {str(link.item_id): link.amount_minor for link in links}
        )
        for link in links:
            item = items[link.item_id]
            amount = shares[str(item.id)]
            ledger.post(
                db,
                db.get(PaymentAttempt, item.attempt_id),
                orders[item.order_id],
                kind="payout_failure",
                key=ledger.source_key(
                    row.provider, "payout_failure", str(uuid5(row.id, str(item.id)))
                ),
                entries=[
                    (item.id, "seller_processing", link.amount_minor),
                    (item.id, "seller_available", -amount),
                    (item.id, "provider_clearing", -(link.amount_minor - amount)),
                ],
                effective_at=now,
                now=now,
                provenance={
                    "payout_id": str(row.id),
                    "returned_minor": returned,
                    "retained_fee_minor": row.amount_minor - returned,
                },
            )
        row.restored_at = now
        return
    for link in links:
        ledger.transfer(
            db,
            row.store_id,
            link.item_id,
            ledger.ProceedsTransfer(
                operation_id=uuid5(row.id, "failure:" + str(link.item_id)),
                authority_id=str(row.id),
                authority_kind="payout_failed",
                source="seller_processing",
                target="seller_available",
                amount_minor=link.amount_minor,
            ),
            now=now,
        )
    row.restored_at = now


def reconcile_failed(db, payout_id, *, now=None):
    now = instant(now)
    row, links, orders, items = locked_request(db, payout_id)
    if row.state == "failed":
        restore_failed(db, row, links, orders, items, now)
        db.flush()
    return dto(row)


def conflict(db, row, observation, reason, now):
    fingerprint = ledger.digest(observation.model_dump(mode="json"))
    db.execute(
        insert(PayoutConflict)
        .values(
            id=uuid4(),
            payout_id=row.id,
            provider=observation.provider,
            event_id=observation.event_id,
            fingerprint=fingerprint,
            reason=reason,
            facts=observation.model_dump(mode="json"),
            recorded_at=now,
        )
        .on_conflict_do_nothing()
    )
    row.reconciliation_required = True
    from .finance_cases import open_case

    open_case(db, "payout", row.id, reason, financial_hold=True, now=now)
    db.flush()
    return dto(row)


def settle(db, row, links, orders, items, *, reversal, now, observed_at):
    shares = (
        allocate_delivery(
            row.returned_minor, {str(link.item_id): link.amount_minor for link in links}
        )
        if reversal
        else {}
    )
    for link in links:
        if (
            not reversal
            and ledger.item_balances(db, link.item_id)["seller_processing"]
            < link.amount_minor
        ):
            return False
    for link in links:
        item = items[link.item_id]
        attempt = db.get(PaymentAttempt, item.attempt_id)
        order = orders[item.order_id]
        kind = "payout_reversal" if reversal else "payout_settlement"
        return_target = "seller_available"
        if reversal and not shipments.paid_scope(db, order):
            return_target = "seller_held"
            row.reconciliation_required = True
        entries = (
            [
                (item.id, "provider_clearing", shares[str(item.id)]),
                (item.id, return_target, -shares[str(item.id)]),
            ]
            if reversal
            else [
                (item.id, "seller_processing", link.amount_minor),
                (item.id, "provider_clearing", -link.amount_minor),
            ]
        )
        if reversal and shares[str(item.id)] == 0:
            continue
        ledger.post(
            db,
            attempt,
            order,
            kind=kind,
            key=ledger.source_key(row.provider, kind, str(uuid5(row.id, str(item.id)))),
            entries=entries,
            effective_at=observed_at,
            now=now,
            provenance={
                "payout_id": str(row.id),
                "operation_id": row.external_operation_id,
                "amount_minor": link.amount_minor,
                "gross_minor": row.amount_minor,
                "fee_minor": row.fee_minor,
                "bank_net_minor": row.bank_net_minor,
            },
        )
    return True


@observed("payout.observe")
def observe(db, observation: TrustedPayoutObservation, *, now=None):
    now = instant(now)
    stub = db.scalar(
        select(PayoutRequest).where(
            PayoutRequest.provider == observation.provider,
            PayoutRequest.reference == observation.reference,
        )
    )
    if not stub:
        reject("Payout unavailable", 404)
    row, links, orders, items = locked_request(db, stub.id)
    for domain, identity in [
        ("event", observation.event_id),
        ("operation", observation.operation_id),
    ]:
        db.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:scope,0))"),
            {
                "scope": "payout-provider-"
                + domain
                + ":"
                + observation.provider
                + ":"
                + identity
            },
        )
    db.execute(
        text("SELECT pg_advisory_xact_lock_shared(hashtextextended(:scope,0))"),
        {"scope": "ledger-provider:" + observation.provider},
    )
    payload = observation.model_dump(mode="json")
    fingerprint = ledger.digest(payload)
    old = db.scalar(
        select(PayoutReceipt).where(
            PayoutReceipt.provider == observation.provider,
            PayoutReceipt.event_id == observation.event_id,
        )
    )
    if old:
        if old.payout_id != row.id or old.fingerprint != fingerprint:
            return conflict(db, row, observation, "event_identity_conflict", now)
        return dto(row)
    if (
        observation.beneficiary_token != row.beneficiary_token
        or observation.amount_minor != row.amount_minor
        or observation.fee_minor != row.fee_minor
        or observation.bank_net_minor != row.bank_net_minor
        or observation.currency != row.currency
    ):
        return conflict(db, row, observation, "binding_mismatch", now)
    if observation.returned_minor is not None and (
        observation.outcome not in {"failed", "reversed"}
        or not row.bank_net_minor <= observation.returned_minor <= row.amount_minor
        or (
            row.returned_minor is not None
            and row.returned_minor != observation.returned_minor
        )
    ):
        return conflict(db, row, observation, "return_amount_mismatch", now)
    if observation.observed_at > now or observation.observed_at < row.created_at:
        return conflict(db, row, observation, "invalid_observation_time", now)
    if not complete_scope(row, links, orders, items):
        return conflict(db, row, observation, "allocation_scope_changed", now)
    if (
        row.external_operation_id
        and row.external_operation_id != observation.operation_id
    ):
        return conflict(db, row, observation, "operation_identity_conflict", now)
    other = db.scalar(
        select(PayoutRequest.id).where(
            PayoutRequest.provider == row.provider,
            PayoutRequest.external_operation_id == observation.operation_id,
            PayoutRequest.id != row.id,
        )
    )
    if other:
        return conflict(db, row, observation, "operation_already_claimed", now)
    if row.state == "requested":
        return conflict(db, row, observation, "not_submitted", now)
    # Persist canonical observations even when an old pending fact changes no state.
    db.add(
        PayoutReceipt(
            payout_id=row.id,
            provider=row.provider,
            event_id=observation.event_id,
            fingerprint=fingerprint,
            outcome=observation.outcome,
            facts=payload,
            recorded_at=db.scalar(select(func.clock_timestamp())),
        )
    )
    db.flush()
    if row.reconciliation_required:
        return dto(row)
    row.external_operation_id = observation.operation_id
    terminal = row.state in {"succeeded", "failed", "reversed"}
    if observation.outcome == "pending":
        if not terminal and (
            row.last_observed_at is None
            or observation.observed_at >= row.last_observed_at
        ):
            row.state = "pending"
    elif observation.outcome == "reversed":
        if row.state == "reversed":
            pass
        elif observation.returned_minor is None:
            return conflict(db, row, observation, "return_amount_unverified", now)
        elif row.state != "succeeded" or (
            row.last_observed_at and observation.observed_at < row.last_observed_at
        ):
            return conflict(db, row, observation, "reversal_without_success", now)
        else:
            row.returned_minor = observation.returned_minor
            if settle(
                db,
                row,
                links,
                orders,
                items,
                reversal=True,
                now=now,
                observed_at=observation.observed_at,
            ):
                row.state = "reversed"
    elif terminal:
        if row.state == "failed" and observation.outcome == "failed":
            if observation.returned_minor is not None:
                row.returned_minor = observation.returned_minor
            restore_failed(db, row, links, orders, items, now)
        if observation.outcome != row.state:
            return conflict(db, row, observation, "terminal_outcome_conflict", now)
    elif row.last_observed_at and observation.observed_at < row.last_observed_at:
        return conflict(db, row, observation, "stale_terminal_outcome", now)
    elif observation.outcome == "failed":
        row.state = "failed"
        row.returned_minor = observation.returned_minor
        restore_failed(db, row, links, orders, items, now)
    elif observation.outcome == "succeeded":
        if not settle(
            db,
            row,
            links,
            orders,
            items,
            reversal=False,
            now=now,
            observed_at=observation.observed_at,
        ):
            return conflict(db, row, observation, "processing_balance_mismatch", now)
        row.state = "succeeded"
    if row.last_observed_at is None or observation.observed_at > row.last_observed_at:
        row.last_observed_at = observation.observed_at
    db.flush()
    return dto(row)
