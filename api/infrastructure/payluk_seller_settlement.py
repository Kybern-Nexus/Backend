"""Read-only seller settlement preflight and canonical evidence validation.

This is deliberately not a release/payout adapter. A local entitlement is not
proof of a provider credit, commission collection or custody-policy acceptance.
"""

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select

from api.infrastructure.jobs.models import utcnow
from api.infrastructure.payluk_api import identifier, minor_units
from api.infrastructure.payluk_capture import (
    CaptureNeedsReview,
    ExpectedCapture,
    validate_escrow_snapshot,
)
from api.infrastructure.payluk_models import PaylukCustomerBinding
from api.infrastructure.payluk_order_bindings import historical_expected
from api.infrastructure.payluk_order_models import PaylukOrderBinding
from api.infrastructure.payluk_persistence import (
    eligible_user,
    profile_digest,
    staging_config,
    user_profile,
)
from api.infrastructure.payluk_settlement_guard import ensure_no_adverse_settlement
from api.modules.buyer_wallet.models import WalletRefund
from api.modules.commerce import item_release, ledger, shipments
from api.modules.commerce.coverage import LocalCoverage
from api.modules.commerce.ledger_models import LedgerItem
from api.modules.commerce.orchestration_models import ReleaseIntent
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.payment_models import PaymentAttempt
from api.v1.app.store.models.store_model import Store
from api.v1.app.user.models.user_model import User


@dataclass(frozen=True, repr=False)
class SellerSettlementTerms:
    """Plain immutable values only; safe after production sessions expire."""

    order_reference: str
    item_id: UUID
    attempt_id: UUID
    intent_id: UUID | None
    expected: ExpectedCapture
    context_digest: str
    credential_scope: str
    assessed_at: datetime
    purchased_quantity: str
    releasable_quantity: str
    commission_basis_minor: int
    commission_minor: int
    seller_net_minor: int
    provider_fee_minor: int
    local_blockers: tuple[str, ...]
    contract_blockers: tuple[str, ...]
    fingerprint: str

    def report(self):
        return {
            "order_reference": self.order_reference,
            "currency": "NGN",
            "merchandise_minor": self.expected.merchandise_minor,
            "delivery_minor": self.expected.delivery_minor,
            "commission_basis_minor": self.commission_basis_minor,
            "commission_minor": self.commission_minor,
            "recorded_provider_fee_minor": self.provider_fee_minor,
            "reported_escrow_fee_minor": self.expected.seller_fee_minor,
            "provider_fee_composition_accepted": False,
            "seller_entitlement_minor": self.seller_net_minor,
            "purchased_quantity": self.purchased_quantity,
            "releasable_quantity": self.releasable_quantity,
            "local_eligibility_satisfied": not self.local_blockers,
            "local_blockers": list(self.local_blockers),
            "provider_contract_blockers": list(self.contract_blockers),
            "release_submission_enabled": False,
            "commission_collected": False,
            "bank_payment_confirmed": False,
        }


def inspect_order(factory, reference, *, config, now=None):
    """Own the transaction: never call while another session holds this order.

    Original buyer/order/attempt lock ordering matches capture/reconciliation. No
    provider requests, writes, releases, commission transfers or financial booking.
    """
    staging_config(config, "PAYLUK_STAGING_RECONCILIATION_ENABLED")
    now = now or utcnow()
    if (
        not isinstance(reference, str)
        or not 1 <= len(reference) <= 32
        or now.tzinfo is None
    ):
        raise CaptureNeedsReview()
    with factory.begin() as db:
        order = db.scalar(
            select(CheckoutOrder).where(CheckoutOrder.reference == reference)
        )
        if not order:
            raise CaptureNeedsReview()
        attempts = list(
            db.scalars(
                select(PaymentAttempt)
                .join(
                    PaylukOrderBinding,
                    PaylukOrderBinding.attempt_id == PaymentAttempt.id,
                )
                .where(
                    PaymentAttempt.order_id == order.id,
                    PaymentAttempt.provider == "payluk",
                    PaymentAttempt.state == "confirmed",
                )
            )
        )
        if len(attempts) != 1:
            raise CaptureNeedsReview()
        attempt_id, buyer_id = attempts[0].id, order.buyer_id
        expected = historical_expected(db, buyer_id, attempt_id, config=config)
        binding = db.get(PaylukOrderBinding, attempt_id)
        items = list(
            db.scalars(
                select(LedgerItem)
                .where(
                    LedgerItem.order_id == order.id, LedgerItem.attempt_id == attempt_id
                )
                .with_for_update()
            )
        )
        if not items:
            raise CaptureNeedsReview()
        if (
            sum(i.paid_merchandise_minor for i in items) != expected.merchandise_minor
            or sum(i.provider_fee_minor for i in items) != expected.seller_fee_minor
            or sum(i.fulfilment_minor for i in items) != expected.delivery_minor
            or any(i.buyer_tax_minor or i.seller_tax_minor for i in items)
            or any(
                i.seller_net_minor + i.commission_minor + i.provider_fee_minor
                != i.paid_merchandise_minor
                for i in items
            )
        ):
            raise CaptureNeedsReview()
        item = items[0]
        plan = item_release.assess(db, order, item, LocalCoverage(), now=now)
        blockers = set(plan["blockers"])
        try:
            ensure_no_adverse_settlement(db, expected, config=config)
        except CaptureNeedsReview:
            blockers.add("provider_settlement_requires_review")
        if not shipments.paid_scope(db, order):
            blockers.add("original_payment_not_eligible")
        if db.scalar(
            select(WalletRefund.id).where(WalletRefund.order_id == order.id).limit(1)
        ):
            blockers.add("buyer_refund_obligation")
        if Decimal(plan["cumulative_quantity"]) != item.quantity:
            blockers.add("full_escrow_quantity_not_releasable")
        if plan["released_minor"] or Decimal(plan["released_quantity"]):
            blockers.add("release_already_recorded")
        if plan["cumulative_minor"] != item.seller_net_minor:
            blockers.add("full_original_financial_basis_not_releasable")
        seller = db.get(PaylukCustomerBinding, binding.seller_binding_id)
        store = db.get(Store, order.store_id)
        owner = db.get(User, store.owner_id) if store else None
        try:
            seller_valid = bool(
                seller
                and seller.state == "verified"
                and eligible_user(owner)
                and seller.user_id == owner.id
                and seller.profile_digest
                == profile_digest(user_profile(owner), owner.id, config)
            )
        except ValueError:
            seller_valid = False
        if not seller_valid:
            blockers.add("seller_identity_requires_review")
        intents = list(
            db.scalars(
                select(ReleaseIntent)
                .where(
                    ReleaseIntent.item_id == item.id,
                    ReleaseIntent.state.in_(
                        {
                            "prepared",
                            "waiting_provider",
                            "submitting",
                            "unknown",
                            "pending",
                        }
                    ),
                )
                .with_for_update()
            )
        )
        if len(intents) > 1:
            raise CaptureNeedsReview()
        intent = intents[0] if intents else None
        if intent and (intent.provider != "payluk" or intent.order_id != order.id):
            raise CaptureNeedsReview()
        if intent and (
            str(intent.coverage_version) != plan["coverage_version"]
            or intent.cumulative_quantity != Decimal(plan["cumulative_quantity"])
            or intent.amount_minor != plan["cumulative_minor"] - plan["released_minor"]
        ):
            blockers.add("release_intent_coverage_changed")
        if intent and intent.submitted_at is not None:
            blockers.add("release_already_submitted")
        contract = ["receipt_controlled_provider_release", "provider_fee_composition"]
        if item.commission_minor:
            contract.append("exact_commission_routing_and_collection")
        if expected.delivery_minor:
            contract.append("merchant_delivery_settlement_and_routing")
        fields = {
            "order_reference": order.reference,
            "item_id": item.id,
            "attempt_id": attempt_id,
            "intent_id": intent.id if intent else None,
            "expected": expected,
            "context_digest": binding.context_digest,
            "credential_scope": binding.credential_scope,
            "assessed_at": now,
            "purchased_quantity": str(item.quantity),
            "releasable_quantity": plan["cumulative_quantity"],
            "commission_basis_minor": item.commission_basis_minor,
            "commission_minor": item.commission_minor,
            "seller_net_minor": item.seller_net_minor,
            "provider_fee_minor": item.provider_fee_minor,
            "local_blockers": tuple(sorted(blockers)),
            "contract_blockers": tuple(sorted(contract)),
        }
        fingerprint = ledger.digest(
            [
                binding.context_digest,
                binding.credential_scope,
                str(item.id),
                str(intent.id) if intent else None,
                plan["coverage_version"],
                plan["cumulative_quantity"],
                item.commission_basis_minor,
                item.commission_minor,
                item.provider_fee_minor,
                item.seller_net_minor,
                fields["local_blockers"],
                fields["contract_blockers"],
            ]
        )
        return SellerSettlementTerms(**fields, fingerprint=fingerprint)


@dataclass(frozen=True, repr=False)
class SellerCreditEvidence:
    """Evidence only: never a TrustedRelease or permission to pay a bank."""

    charge_id: str = field(repr=False)
    amount_minor: int
    terms_fingerprint: str


def verify_uncommissioned_credit(
    terms, escrow, transaction, *, now=None, max_age_seconds=120
):
    """Validate seller cash when no local commission or delivery is due.

    Nonzero commission cannot be inferred from an escrow fee or aggregate wallet.
        No amount is booked; this does not certify the provider fee's composition,
        waiver compliance, commission collection, release-policy acceptance or bank receipt.
    """
    now = now or utcnow()
    try:
        if (
            not isinstance(terms, SellerSettlementTerms)
            or terms.local_blockers
            or terms.commission_minor
            or terms.expected.delivery_minor
            or type(max_age_seconds) is not int
            or not 1 <= max_age_seconds <= 600
            or not 0 <= (now - terms.assessed_at).total_seconds() <= max_age_seconds
            or Decimal(terms.releasable_quantity) != Decimal(terms.purchased_quantity)
        ):
            raise ValueError()
        validate_escrow_snapshot(terms.expected, escrow, now=now)
        if escrow["status"] != "COMPLETED" or escrow["state"] != "CLOSED":
            raise ValueError()
        details = transaction.get("escrowDetails")
        if (
            transaction.get("transactionType") != "escrow"
            or transaction.get("creditType") != "credit"
            or transaction.get("status") != "success"
            or transaction.get("currency") != "NGN"
            or transaction.get("customerId", terms.expected.seller_id)
            != terms.expected.seller_id
            or transaction.get("environment", terms.expected.environment) != terms.expected.environment
            or (
                "merchantId" in transaction
                and (
                    type(transaction["merchantId"]) is not int
                    or transaction["merchantId"] != terms.expected.merchant_id
                )
            )
            or not isinstance(details, dict)
            or details.get("paymentToken") != terms.expected.token
            or (
                "escrowId" in details
                and details["escrowId"] != terms.expected.escrow_id
            )
            or minor_units(transaction.get("amount")) != terms.seller_net_minor
            or minor_units(transaction.get("fee")) != terms.provider_fee_minor
            or terms.seller_net_minor + terms.provider_fee_minor
            != terms.expected.merchandise_minor
        ):
            raise ValueError()
        return SellerCreditEvidence(
            identifier(transaction.get("id")), terms.seller_net_minor, terms.fingerprint
        )
    except (ValueError, TypeError, KeyError, AttributeError):
        raise CaptureNeedsReview() from None
