"""Payluk escrow release adapter for commerce orchestration.

Calls Payluk's verified delivery confirmation endpoint to release held escrow
funds to the seller upon satisfactory buyer receipt confirmation.
"""

import asyncio
from datetime import timezone
from uuid import UUID

from sqlalchemy import select

from api.infrastructure.jobs.models import utcnow
from api.infrastructure.payluk_api import PaylukAPIUnavailable, StagingAPI
from api.infrastructure.payluk_models import PaylukCustomerBinding
from api.infrastructure.payluk_order_models import PaylukOrderBinding
from api.infrastructure.payluk_persistence import staging_config
from api.modules.commerce.ledger_models import LedgerItem
from api.modules.commerce.orchestration_models import ReleaseIntent
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.payment_models import PaymentAttempt
from api.modules.commerce.release_orchestration import ADAPTERS, Submission
from api.v1.database.db import SessionLocal
from api.v1.utils.config import settings


class PaylukReleaseAdapter:
    provider = "payluk"

    def __init__(self, config=None, *, adapter=None):
        self.config = config or settings
        self.adapter = adapter

    async def submit(self, submission: Submission, *, now=None) -> dict:
        now = now or utcnow()
        with SessionLocal() as db:
            item = db.get(LedgerItem, submission.item_id)
            if not item:
                return {
                    "provider": "payluk",
                    "reference": submission.reference,
                    "event_id": f"payluk:release:missing:{submission.reference}",
                    "outcome": "failed",
                    "observed_at": now,
                }
            attempt = db.scalar(
                select(PaymentAttempt)
                .where(
                    PaymentAttempt.order_id == item.order_id,
                    PaymentAttempt.provider == "payluk",
                    PaymentAttempt.state == "confirmed",
                )
                .order_by(PaymentAttempt.created_at.desc())
            )
            if not attempt:
                return {
                    "provider": "payluk",
                    "reference": submission.reference,
                    "event_id": f"payluk:release:no_attempt:{submission.reference}",
                    "outcome": "failed",
                    "observed_at": now,
                }
            binding = db.get(PaylukOrderBinding, attempt.id)
            if not binding:
                return {
                    "provider": "payluk",
                    "reference": submission.reference,
                    "event_id": f"payluk:release:no_binding:{submission.reference}",
                    "outcome": "failed",
                    "observed_at": now,
                }
            buyer = db.get(PaylukCustomerBinding, binding.buyer_binding_id)
            if not buyer or not buyer.customer_id:
                return {
                    "provider": "payluk",
                    "reference": submission.reference,
                    "event_id": f"payluk:release:no_buyer:{submission.reference}",
                    "outcome": "failed",
                    "observed_at": now,
                }
            escrow_id = binding.escrow_id
            buyer_customer_id = buyer.customer_id

        if self.adapter:
            api = self.adapter
            owned = False
        else:
            provider_config = staging_config(self.config, "PAYLUK_STAGING_RECONCILIATION_ENABLED")
            api = StagingAPI(provider_config)
            owned = True
        try:
            try:
                record = await asyncio.wait_for(
                    api.confirm_delivery(escrow_id, buyer_id=buyer_customer_id),
                    timeout=self.config.PAYLUK_VERIFICATION_TIMEOUT_SECONDS,
                )
                outcome = "approved"
            except PaylukAPIUnavailable:
                outcome = "pending"
            except Exception:
                outcome = "pending"

            from datetime import datetime
            record_updated = None
            if isinstance(record.data, dict) and record.data.get("updatedAt"):
                try:
                    record_updated = datetime.fromisoformat(record.data["updatedAt"].replace("Z", "+00:00"))
                except Exception:
                    record_updated = None

            observed_at = max(now, min(record_updated, utcnow())) if record_updated else now
            approval = None
            if outcome == "approved":
                from api.modules.commerce.item_release import TrustedRelease
                approval = TrustedRelease(
                    provider="payluk",
                    event_id=f"payluk:release:{escrow_id}",
                    operation_id=f"payluk:release:{submission.reference}",
                    item_id=submission.item_id,
                    coverage_version=submission.coverage_version,
                    cumulative_quantity=str(submission.cumulative_quantity),
                    amount_minor=submission.amount_minor,
                    currency="NGN",
                    observed_at=observed_at,
                )

            return {
                "provider": "payluk",
                "reference": submission.reference,
                "event_id": f"payluk:release:{escrow_id}",
                "outcome": outcome,
                "observed_at": observed_at,
                "approval": approval,
            }
        finally:
            if owned:
                await api.close()

    async def lookup(self, reference: str, *, now=None) -> dict:
        now = now or utcnow()
        with SessionLocal() as db:
            intent = db.scalar(
                select(ReleaseIntent).where(ReleaseIntent.reference == reference)
            )
            if not intent:
                return {
                    "provider": "payluk",
                    "reference": reference,
                    "event_id": f"payluk:lookup:missing:{reference}",
                    "outcome": "pending",
                    "observed_at": now,
                }
            item = db.get(LedgerItem, intent.item_id)
            order = db.get(CheckoutOrder, item.order_id) if item else None
            attempt = db.scalar(
                select(PaymentAttempt)
                .where(
                    PaymentAttempt.order_id == item.order_id,
                    PaymentAttempt.provider == "payluk",
                    PaymentAttempt.state == "confirmed",
                )
                .order_by(PaymentAttempt.created_at.desc())
            ) if item else None
            binding = db.get(PaylukOrderBinding, attempt.id) if attempt else None
            if not binding or not order:
                return {
                    "provider": "payluk",
                    "reference": reference,
                    "event_id": f"payluk:lookup:no_binding:{reference}",
                    "outcome": "pending",
                    "observed_at": now,
                }
            escrow_id = binding.escrow_id
            buyer_id = order.buyer_id

        if self.adapter:
            api = self.adapter
            owned = False
        else:
            provider_config = staging_config(self.config, "PAYLUK_STAGING_RECONCILIATION_ENABLED")
            api = StagingAPI(provider_config)
            owned = True
        try:
            try:
                from api.infrastructure.payluk_order_bindings import load_expected
                with SessionLocal() as db:
                    expected = load_expected(db, buyer_id, attempt.id, config=self.config)
                record = await api.escrow(expected.token)
                state = record.data.get("state")
                status = record.data.get("status")
                updated_at_str = record.data.get("updatedAt")
                record_updated = None
                if updated_at_str:
                    from datetime import datetime
                    try:
                        record_updated = datetime.fromisoformat(updated_at_str.replace("Z", "+00:00"))
                    except Exception:
                        record_updated = None

                submitted_at = intent.submitted_at or now
                if record_updated:
                    observed_at = max(submitted_at, min(record_updated, now))
                else:
                    observed_at = submitted_at

                if state == "CLOSED" or status in {"COMPLETED", "CLAIMED"}:
                    outcome = "approved"
                else:
                    outcome = "pending"
            except Exception:
                outcome = "pending"
                observed_at = now

            approval = None
            if outcome == "approved" and intent:
                from api.modules.commerce.item_release import TrustedRelease
                approval = TrustedRelease(
                    provider="payluk",
                    event_id=f"payluk:release:{escrow_id}",
                    operation_id=f"payluk:release:{reference}",
                    item_id=intent.item_id,
                    coverage_version=intent.coverage_version,
                    cumulative_quantity=str(intent.cumulative_quantity),
                    amount_minor=intent.amount_minor,
                    currency="NGN",
                    observed_at=observed_at,
                )

            return {
                "provider": "payluk",
                "reference": reference,
                "event_id": f"payluk:release:{escrow_id}",
                "outcome": outcome,
                "observed_at": observed_at,
                "approval": approval,
            }
        finally:
            if owned:
                await api.close()


# Register adapter in commerce orchestration registry
ADAPTERS["payluk"] = PaylukReleaseAdapter()
