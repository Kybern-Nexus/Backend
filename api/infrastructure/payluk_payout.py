"""Payluk payout adapter for commerce orchestration.

Executes seller withdrawals to confirmed Nigerian bank accounts through Payluk's
two-step payment intent and verification flow.
"""

import asyncio
from hashlib import sha256
from uuid import UUID

import httpx
from sqlalchemy import select

from api.infrastructure.jobs.models import utcnow
from api.infrastructure.payluk import provider_environment
from api.infrastructure.payluk_api import PaylukAPIUnavailable, StagingAPI
from api.infrastructure.payluk_financial_evidence import payout_evidence
from api.infrastructure.payluk_json import canonical
from api.infrastructure.payluk_models import PaylukCustomerBinding
from api.infrastructure.payluk_order_bindings import credential_scope
from api.infrastructure.payluk_payout_quote_models import PaylukPayoutQuote
from api.infrastructure.payluk_payout_quotes import version as quote_version
from api.infrastructure.payluk_persistence import staging_config
from api.infrastructure.payluk_seller_bank import details
from api.infrastructure.payluk_seller_bank_models import PaylukSellerBank
from api.modules.commerce.payout_adapters import PayoutSubmission
from api.modules.commerce.payout_dispatch import ADAPTERS
from api.modules.commerce.payout_models import PayoutRequest
from api.modules.commerce.payouts import TrustedPayoutObservation
from api.v1.database.db import SessionLocal
from api.v1.utils.config import settings


class PaylukPayoutAdapter:
    provider = "payluk"

    def __init__(self, config=None, *, adapter=None, session_factory=None):
        self.config = config or settings
        self.adapter = adapter
        self.session_factory = session_factory or SessionLocal

    def _resolve_details(self, beneficiary_token: str):
        prefix = "payluk:bank:"
        if not beneficiary_token.startswith(prefix):
            raise ValueError("Invalid Payluk beneficiary token")
        bank_id = UUID(beneficiary_token[len(prefix) :])

        with self.session_factory() as db:
            bank = db.get(PaylukSellerBank, bank_id)
            if not bank:
                raise ValueError("Bank details not found")
            binding = db.get(PaylukCustomerBinding, bank.binding_id)
            if not binding or not binding.customer_id:
                raise ValueError("Customer binding not found")
            bank_info = details(bank, self.config)
            return binding.customer_id, bank_info

    async def submit(self, request: PayoutSubmission) -> TrustedPayoutObservation:
        now = utcnow()
        customer_id, bank_info = self._resolve_details(request.beneficiary_token)
        provider_id, quoted_at = self._prepared_quote(request)

        if self.adapter:
            api = self.adapter
            owned = False
        else:
            provider_config = staging_config(
                self.config, "PAYLUK_STAGING_SELLER_BANK_ENABLED"
            )
            api = StagingAPI(provider_config)
            owned = True

        try:
            staged = await asyncio.wait_for(
                api.transaction(request.reference, customer_id=customer_id),
                timeout=self.config.PAYLUK_VERIFICATION_TIMEOUT_SECONDS,
            )
            _, state, _ = payout_evidence(
                staged.data,
                request,
                customer_id=customer_id,
                bank=bank_info,
                merchant_id=self.config.PAYLUK_MERCHANT_ID,
                environment=provider_environment(self.config),
                earliest=quoted_at,
                now=utcnow(),
                operation_id=provider_id,
            )
            if state != "pending":
                raise ValueError("Quoted intent is no longer unexecuted")
            if owned:
                await asyncio.sleep(6.2)

            await asyncio.wait_for(
                api.verify_payment(request.reference, customer_id=customer_id),
                timeout=self.config.PAYLUK_VERIFICATION_TIMEOUT_SECONDS,
            )
            if owned:
                await asyncio.sleep(6.2)
            # Execution acknowledgements do not prove bank payment. Always read
            # the resulting customer-scoped transaction and verify its binding.
            record = await asyncio.wait_for(
                api.transaction(request.reference, customer_id=customer_id),
                timeout=self.config.PAYLUK_VERIFICATION_TIMEOUT_SECONDS,
            )
            return self._observation(
                record.data,
                request,
                customer_id=customer_id,
                bank=bank_info,
                earliest=now,
                operation_id=provider_id,
            )
        finally:
            if owned:
                await api.close()

    def _prepared_quote(self, request):
        with self.session_factory() as db:
            quote = db.scalar(
                select(PaylukPayoutQuote).where(
                    PaylukPayoutQuote.reference == request.reference
                )
            )
            payout = (
                db.get(PayoutRequest, quote.payout_id)
                if quote and quote.payout_id
                else None
            )
            if (
                not quote
                or not payout
                or quote.state != "consumed"
                or payout.state != "submitting"
                or payout.provider != "payluk"
                or payout.store_id != quote.store_id
                or payout.reference != request.reference
                or payout.beneficiary_token != request.beneficiary_token
                or quote.expires_at <= utcnow()
                or quote.version != quote_version(quote)
                or quote.credential_scope != credential_scope(self.config)
                or quote.amount_minor != request.bank_net_minor
                or quote.fee_minor != request.fee_minor
                or quote.amount_minor + quote.fee_minor != request.amount_minor
                or request.beneficiary_token != f"payluk:bank:{quote.bank_id}"
            ):
                raise ValueError("A confirmed current provider fee quote is required")
            return quote.provider_id, quote.created_at

    async def lookup(self, reference: str) -> TrustedPayoutObservation | None:
        """Read provider status only; uncertainty never authorizes another payout."""
        with self.session_factory() as db:
            payout = db.scalar(
                select(PayoutRequest).where(PayoutRequest.reference == reference)
            )
            if not payout:
                return None
            beneficiary_token = payout.beneficiary_token
            amount_minor = payout.amount_minor
            fee_minor = payout.fee_minor
            bank_net_minor = payout.bank_net_minor
            currency = payout.currency
            created_at = payout.created_at
            operation_id = payout.external_operation_id

        try:
            customer_id, bank_info = self._resolve_details(beneficiary_token)
        except ValueError:
            return None

        if self.adapter:
            api = self.adapter
            owned = False
        else:
            provider_config = staging_config(
                self.config, "PAYLUK_STAGING_SELLER_BANK_ENABLED"
            )
            api = StagingAPI(provider_config)
            owned = True

        try:
            # The submission fence has already been committed. Even an unavailable
            # or missing transaction is not evidence that submission never ran.
            # verify_payment is the execution step, so recovery must not call it.
            record = await asyncio.wait_for(
                api.transaction(reference, customer_id=customer_id),
                timeout=self.config.PAYLUK_VERIFICATION_TIMEOUT_SECONDS,
            )
            request = PayoutSubmission(
                provider="payluk",
                reference=reference,
                amount_minor=amount_minor,
                fee_minor=fee_minor,
                bank_net_minor=bank_net_minor,
                currency=currency,
                beneficiary_token=beneficiary_token,
            )
            return self._observation(
                record.data,
                request,
                customer_id=customer_id,
                bank=bank_info,
                earliest=created_at,
                operation_id=operation_id,
            )
        except (
            ValueError,
            TypeError,
            PaylukAPIUnavailable,
            TimeoutError,
            httpx.HTTPError,
        ):
            return None
        finally:
            if owned:
                await api.close()

    def _observation(self, data, request, *, customer_id, bank, earliest, operation_id):
        ident, status, observed_at = payout_evidence(
            data,
            request,
            customer_id=customer_id,
            bank=bank,
            merchant_id=self.config.PAYLUK_MERCHANT_ID,
            environment=provider_environment(self.config),
            earliest=earliest,
            now=utcnow(),
            operation_id=operation_id,
        )
        digest = sha256(canonical(data).encode()).hexdigest()
        return TrustedPayoutObservation(
            provider="payluk",
            reference=request.reference,
            event_id=f"payluk:payout:{ident}:{digest}",
            operation_id=ident,
            outcome="succeeded" if status == "success" else status,
            amount_minor=request.amount_minor,
            fee_minor=request.fee_minor,
            bank_net_minor=request.bank_net_minor,
            currency=request.currency,
            beneficiary_token=request.beneficiary_token,
            observed_at=observed_at,
            # Payluk's accepted contract restores the withdrawal AND its fee.
            # Only the fully matched customer-scoped canonical transaction above
            # authorizes this; an acknowledgement/webhook never restores cash.
            returned_minor=request.amount_minor
            if status in {"failed", "reversed"}
            else None,
        )


ADAPTERS["payluk"] = PaylukPayoutAdapter()
