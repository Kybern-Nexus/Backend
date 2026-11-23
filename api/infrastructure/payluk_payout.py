"""Payluk payout adapter for commerce orchestration.

Executes seller withdrawals to confirmed Nigerian bank accounts through Payluk's
two-step payment intent and verification flow.
"""

import asyncio
from datetime import datetime
from uuid import UUID

from sqlalchemy import select

from api.infrastructure.jobs.models import utcnow
from api.infrastructure.payluk_api import PaylukAPIUnavailable, StagingAPI
from api.infrastructure.payluk_models import PaylukCustomerBinding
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
        bank_id = UUID(beneficiary_token[len(prefix):])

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

        if self.adapter:
            api = self.adapter
            owned = False
        else:
            provider_config = staging_config(self.config, "PAYLUK_STAGING_SELLER_BANK_ENABLED")
            api = StagingAPI(provider_config)
            owned = True

        try:
            create_res = await asyncio.wait_for(
                api.create_withdrawal(
                    customer_id=customer_id,
                    amount_minor=request.bank_net_minor,
                    bank_code=bank_info["bankCode"],
                    account_number=bank_info["accountNumber"],
                    account_name=bank_info["accountName"],
                    bank_name=bank_info.get("bankName", "Bank"),
                    reference=request.reference,
                ),
                timeout=self.config.PAYLUK_VERIFICATION_TIMEOUT_SECONDS,
            )

            if owned:
                await asyncio.sleep(6.2)

            verify_res = await asyncio.wait_for(
                api.verify_payment(request.reference, customer_id=customer_id),
                timeout=self.config.PAYLUK_VERIFICATION_TIMEOUT_SECONDS,
            )
            data = verify_res.data
            if owned and "status" not in data:
                await asyncio.sleep(6.2)
                tx_res = await asyncio.wait_for(
                    api.transaction(request.reference, customer_id=customer_id),
                    timeout=self.config.PAYLUK_VERIFICATION_TIMEOUT_SECONDS,
                )
                data = tx_res.data
            status = str(data.get("status", "")).lower()
            if status in {"success", "succeeded", "completed"}:
                outcome = "succeeded"
            elif status in {"failed", "rejected"}:
                outcome = "failed"
            elif status == "reversed":
                outcome = "reversed"
            else:
                outcome = "pending"

            observed_at = now
            raw_updated = data.get("updatedAt") or data.get("createdAt")
            if raw_updated:
                try:
                    parsed = datetime.fromisoformat(str(raw_updated).replace("Z", "+00:00"))
                    observed_at = max(now, min(parsed, utcnow())) if owned else parsed
                except Exception:
                    observed_at = now

            op_id = str(data.get("id") or create_res.data.get("id") or request.reference)

            return TrustedPayoutObservation(
                provider="payluk",
                reference=request.reference,
                event_id=f"payluk:payout:{op_id}:{int(observed_at.timestamp())}",
                operation_id=op_id,
                outcome=outcome,
                amount_minor=request.amount_minor,
                fee_minor=request.fee_minor,
                bank_net_minor=request.bank_net_minor,
                currency=request.currency,
                beneficiary_token=request.beneficiary_token,
                observed_at=observed_at,
                returned_minor=request.bank_net_minor if outcome in {"failed", "reversed"} else None,
            )
        finally:
            if owned:
                await api.close()

    async def lookup(self, reference: str) -> TrustedPayoutObservation | None:
        now = utcnow()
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
            created_at = getattr(payout, "created_at", None)

        try:
            customer_id, bank_info = self._resolve_details(beneficiary_token)
        except Exception:
            customer_id, bank_info = None, None

        if self.adapter:
            api = self.adapter
            owned = False
        else:
            provider_config = staging_config(self.config, "PAYLUK_STAGING_SELLER_BANK_ENABLED")
            api = StagingAPI(provider_config)
            owned = True

        try:
            try:
                record = await asyncio.wait_for(
                    api.transaction(reference, customer_id=customer_id),
                    timeout=self.config.PAYLUK_VERIFICATION_TIMEOUT_SECONDS,
                )
            except PaylukAPIUnavailable:
                if not owned or not customer_id or not bank_info:
                    raise
                await asyncio.wait_for(
                    api.create_withdrawal(
                        customer_id=customer_id,
                        amount_minor=bank_net_minor,
                        bank_code=bank_info["bankCode"],
                        account_number=bank_info["accountNumber"],
                        account_name=bank_info["accountName"],
                        bank_name=bank_info.get("bankName", "Bank"),
                        reference=reference,
                    ),
                    timeout=self.config.PAYLUK_VERIFICATION_TIMEOUT_SECONDS,
                )
                await asyncio.sleep(6.2)
                await asyncio.wait_for(
                    api.verify_payment(reference, customer_id=customer_id),
                    timeout=self.config.PAYLUK_VERIFICATION_TIMEOUT_SECONDS,
                )
                await asyncio.sleep(6.2)
                record = await asyncio.wait_for(
                    api.transaction(reference, customer_id=customer_id),
                    timeout=self.config.PAYLUK_VERIFICATION_TIMEOUT_SECONDS,
                )
            data = record.data
            status = str(data.get("status", "")).lower()
            if owned and status == "pending" and customer_id:
                await asyncio.sleep(6.2)
                await asyncio.wait_for(
                    api.verify_payment(reference, customer_id=customer_id),
                    timeout=self.config.PAYLUK_VERIFICATION_TIMEOUT_SECONDS,
                )
                await asyncio.sleep(6.2)
                record = await asyncio.wait_for(
                    api.transaction(reference, customer_id=customer_id),
                    timeout=self.config.PAYLUK_VERIFICATION_TIMEOUT_SECONDS,
                )
                data = record.data
                status = str(data.get("status", "")).lower()
            if status in {"success", "succeeded", "completed"}:
                outcome = "succeeded"
            elif status in {"failed", "rejected"}:
                outcome = "failed"
            elif status == "reversed":
                outcome = "reversed"
            else:
                outcome = "pending"

            observed_at = now
            raw_updated = data.get("updatedAt") or data.get("createdAt")
            if raw_updated:
                try:
                    parsed = datetime.fromisoformat(str(raw_updated).replace("Z", "+00:00"))
                    observed_at = (
                        max(created_at, min(parsed, utcnow()))
                        if owned and created_at
                        else parsed
                    )
                except Exception:
                    observed_at = now

            op_id = str(data.get("id") or reference)

            return TrustedPayoutObservation(
                provider="payluk",
                reference=reference,
                event_id=f"payluk:payout:{op_id}:{int(observed_at.timestamp())}",
                operation_id=op_id,
                outcome=outcome,
                amount_minor=amount_minor,
                fee_minor=fee_minor,
                bank_net_minor=bank_net_minor,
                currency=currency,
                beneficiary_token=beneficiary_token,
                observed_at=observed_at,
                returned_minor=bank_net_minor if outcome in {"failed", "reversed"} else None,
            )
        except Exception:
            return None
        finally:
            if owned:
                await api.close()


ADAPTERS["payluk"] = PaylukPayoutAdapter()
