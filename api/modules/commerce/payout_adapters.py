"""Provider-neutral payout I/O contract; no adapter is active by default.

External calls run only after the durable submission fence commits. SDK response
normalization/signature checks belong to the selected, accepted adapter; opaque
beneficiary tokens are never HTTP browser input or diagnostic text.
"""

from dataclasses import dataclass, field
from typing import Protocol, TYPE_CHECKING

if TYPE_CHECKING:
    from .payouts import TrustedPayoutObservation


@dataclass(frozen=True)
class PayoutSubmission:
    provider: str
    reference: str
    amount_minor: int
    fee_minor: int
    bank_net_minor: int
    currency: str
    beneficiary_token: str = field(repr=False)


class PayoutAdapter(Protocol):
    provider: str

    async def submit(self, request: PayoutSubmission) -> "TrustedPayoutObservation": ...

    async def lookup(self, reference: str) -> "TrustedPayoutObservation | None": ...


class PayoutExecutionUnavailable(RuntimeError):
    pass


async def execute(
    factory, payout_id, adapter: PayoutAdapter | None = None, *, lookup_only=False
):
    """One durable submission claim; every uncertain retry uses lookup only.

    A crash after claim but before/after the external call remains submitting and
    must be reconciled. An empty lookup is not proof of a failed payment and never
    permits another submit. No default live adapter or network endpoint exists.
    """
    from . import payouts

    if adapter is None:
        raise PayoutExecutionUnavailable("Payout execution is not available")
    with factory.begin() as db:
        context = payouts.submission_context(db, payout_id)
        if context["provider"] != adapter.provider:
            raise PayoutExecutionUnavailable("Payout provider is unavailable")
        submit = False
        if context["state"] == "requested" and not lookup_only:
            submit = payouts.claim_submission(db, payout_id)
            context = payouts.submission_context(db, payout_id)
        if (
            not submit
            and context["state"] not in {"submitting", "unknown", "pending"}
            and not lookup_only
        ):
            return {
                "state": context["state"],
                "reconciliation_required": context["reconciliation_required"],
                "submitted": False,
            }
        if context["state"] == "requested":
            return {
                "state": "requested",
                "submitted": False,
                "reconciliation_required": context["reconciliation_required"],
            }
        request = PayoutSubmission(
            provider=context["provider"],
            reference=context["reference"],
            amount_minor=context["amount_minor"],
            fee_minor=context["fee_minor"],
            bank_net_minor=context["bank_net_minor"],
            currency=context["currency"],
            beneficiary_token=context["beneficiary_token"],
        )
    try:
        fact = (
            await adapter.submit(request)
            if submit
            else await adapter.lookup(request.reference)
        )
        if fact is None:
            with factory.begin() as db:
                result = payouts.mark_unknown(db, payout_id)
            return result
        if (
            fact.provider != context["provider"]
            or fact.reference != context["reference"]
        ):
            from api.infrastructure.jobs.models import utcnow

            with factory.begin() as db:
                row, _, _, _ = payouts.locked_request(db, payout_id)
                payouts.conflict(db, row, fact, "runner_binding_mismatch", utcnow())
                return payouts.mark_unknown(db, payout_id)
        with factory.begin() as db:
            return payouts.observe(db, fact)
    except Exception:
        # Preserve the submission fence without persisting SDK exceptions, tokens,
        # bank details or response bodies. Process cancellation is also safe: the
        # committed submitting state forces lookup next time.
        with factory.begin() as db:
            result = payouts.mark_unknown(db, payout_id)
        return result
