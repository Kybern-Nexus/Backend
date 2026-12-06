"""Full standard-escrow release backed by canonical seller cash evidence."""

import asyncio
import json
from dataclasses import dataclass
from decimal import Decimal
from uuid import uuid4

import httpx
from sqlalchemy import select

from api.infrastructure import payluk_basket_plan
from api.infrastructure.jobs.models import utcnow
from api.infrastructure.payluk_api import PaylukAPIUnavailable, StagingAPI
from api.infrastructure.payluk_capture import ExpectedCapture
from api.infrastructure.payluk_crypto import open_payload
from api.infrastructure.payluk_escrow_models import PaylukEscrowDispatch
from api.infrastructure.payluk_escrows import aad as escrow_aad
from api.infrastructure.payluk_financial_evidence import (
    full_release_scope,
    release_evidence,
)
from api.infrastructure.payluk_milestone_contract import (
    CommittedWrite,
    confirm_milestone,
    confirmation_digest,
)
from api.infrastructure.payluk_order_bindings import historical_expected
from api.infrastructure.payluk_persistence import staging_config
from api.modules.catalog.precision import text
from api.modules.commerce import receipts
from api.modules.commerce.item_release import TrustedRelease
from api.modules.commerce.ledger_models import LedgerItem
from api.modules.commerce.orchestration_models import ReleaseIntent
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.release_orchestration import ADAPTERS, Submission
from api.v1.database.db import SessionLocal
from api.v1.utils.config import settings


@dataclass(frozen=True)
class ReleaseContext:
    request: Submission
    expected: ExpectedCapture
    quantity: Decimal
    seller_net_minor: int
    buyer_confirmed_quantity: Decimal = Decimal(0)
    milestone_id: str | None = None
    item_balanced: bool = True
    commission_minor: int = 0


class PaylukReleaseAdapter:
    provider = "payluk"

    def __init__(self, config=None, *, adapter=None, session_factory=None):
        self.config = config or settings
        self.adapter = adapter
        self.session_factory = session_factory or SessionLocal

    def _context(self, reference, submission=None):
        # Return plain values before leaving the session; no detached ORM reads.
        with self.session_factory() as db:
            intent = db.scalar(
                select(ReleaseIntent).where(ReleaseIntent.reference == reference)
            )
            if (
                not intent
                or intent.provider != self.provider
                or not intent.submitted_at
            ):
                raise ValueError("No submitted release binding")
            item = db.get(LedgerItem, intent.item_id)
            order = db.get(CheckoutOrder, intent.order_id)
            if not item or not order or item.order_id != order.id:
                raise ValueError("Release item binding does not match")
            items = list(
                db.scalars(
                    select(LedgerItem.id).where(
                        LedgerItem.attempt_id == item.attempt_id
                    )
                )
            )
            if not items or item.id not in items:
                raise ValueError("Escrow does not cover this ledger item")
            expected = historical_expected(
                db, order.buyer_id, item.attempt_id, config=self.config
            )
            milestone_id = None
            item_balanced = True
            if len(items) >= 2:
                dispatch = db.get(PaylukEscrowDispatch, item.attempt_id)
                if not dispatch or not dispatch.encrypted_response:
                    raise ValueError("Missing milestone escrow dispatch provenance")
                saved = json.loads(
                    open_payload(
                        dispatch.encrypted_response,
                        escrow_aad(dispatch),
                        self.config,
                    )
                )
                plan = payluk_basket_plan.build(
                    order.snapshot,
                    minimum_minor=self.config.PAYLUK_STANDARD_MINIMUM_MINOR,
                )
                bound = payluk_basket_plan.bind_milestones(
                    plan, saved.get("milestones"), seller_id=expected.seller_id
                )
                milestone_id = bound[item.order_item_key].milestone_id
                item_balanced = (
                    item.seller_net_minor + item.commission_minor + item.provider_fee_minor
                    == item.paid_merchandise_minor
                )
            request = Submission(
                self.provider,
                reference,
                item.id,
                intent.coverage_version,
                text(intent.cumulative_quantity),
                intent.amount_minor,
            )
            if submission is not None and submission != request:
                raise ValueError("Release request differs from persisted intent")
            full_release_scope(
                request, quantity=item.quantity, seller_net_minor=item.seller_net_minor
            )
            return ReleaseContext(
                request,
                expected,
                item.quantity,
                item.seller_net_minor,
                receipts.confirmed(db, item.id),
                milestone_id=milestone_id,
                item_balanced=item_balanced,
                commission_minor=getattr(item, "commission_minor", 0),
            )

    @staticmethod
    def _pending(reference, now):
        return {
            "provider": "payluk",
            "reference": reference,
            "event_id": f"payluk:release:pending:{reference}:{now.isoformat()}",
            "outcome": "pending",
            "observed_at": now,
            "approval": None,
        }

    async def _read(self, api, context, *, now=None):
        expected, request = context.expected, context.request
        escrow = await asyncio.wait_for(
            api.escrow(expected.token, customer_id=expected.seller_id),
            timeout=self.config.PAYLUK_VERIFICATION_TIMEOUT_SECONDS,
        )
        credit = await asyncio.wait_for(
            api.escrow_credit(
                expected.token,
                customer_id=expected.seller_id,
                created_at=expected.created_at,
            ),
            timeout=self.config.PAYLUK_VERIFICATION_TIMEOUT_SECONDS,
        )
        observed_at = now or utcnow()
        operation, observed_at = release_evidence(
            expected,
            escrow.data,
            credit.data,
            amount_minor=request.amount_minor,
            now=observed_at,
            commission_minor=context.commission_minor,
        )
        event = f"payluk:release:{operation}"
        approval = TrustedRelease(
            provider=self.provider,
            event_id=event,
            operation_id=f"payluk:credit:{operation}",
            item_id=request.item_id,
            coverage_version=request.coverage_version,
            cumulative_quantity=request.cumulative_quantity,
            amount_minor=request.amount_minor,
            currency=request.currency,
            observed_at=observed_at,
        )
        return {
            "provider": self.provider,
            "reference": request.reference,
            "event_id": event,
            "outcome": "approved",
            "observed_at": observed_at,
            "approval": approval,
        }

    async def _execute(self, reference, submission=None, *, now=None):
        api = None
        try:
            context = self._context(reference, submission)
            # Guard before any provider write, including when tested with an injected client.
            full_release_scope(
                context.request,
                quantity=context.quantity,
                seller_net_minor=context.seller_net_minor,
            )
            if context.milestone_id is None:
                if (
                    context.seller_net_minor
                    + context.commission_minor
                    + context.expected.seller_fee_minor
                    != context.expected.merchandise_minor
                ):
                    raise ValueError(
                        "Recorded seller entitlement differs from provider terms"
                    )
            elif not context.item_balanced:
                raise ValueError(
                    "Recorded seller entitlement differs from item terms"
                )
            if submission is not None and (
                context.buyer_confirmed_quantity != context.quantity
            ):
                # Never turn a local silence deadline into buyer consent. The
                # provider's seller-claim protocol is a distinct financial write.
                raise ValueError("Buyer receipt confirmation is required")
            api = self.adapter or StagingAPI(
                staging_config(self.config, "PAYLUK_STAGING_RECONCILIATION_ENABLED")
            )
            if submission is not None:
                if context.milestone_id is not None:
                    fence = CommittedWrite(
                        uuid4(),
                        confirmation_digest(
                            context.expected.escrow_id,
                            context.milestone_id,
                            context.expected.buyer_id,
                        ),
                    )
                    await asyncio.wait_for(
                        confirm_milestone(
                            api,
                            escrow_id=context.expected.escrow_id,
                            milestone_id=context.milestone_id,
                            buyer_id=context.expected.buyer_id,
                            fence=fence,
                        ),
                        timeout=self.config.PAYLUK_VERIFICATION_TIMEOUT_SECONDS,
                    )
                else:
                    await asyncio.wait_for(
                        api.confirm_delivery(
                            context.expected.escrow_id,
                            buyer_id=context.expected.buyer_id,
                        ),
                        timeout=self.config.PAYLUK_VERIFICATION_TIMEOUT_SECONDS,
                    )
            # Ignore the write acknowledgement. Both paths use identical scoped
            # canonical reads; a closed/refunded/split escrow cannot approve cash.
            return await self._read(api, context, now=now)
        except (
            ValueError,
            TypeError,
            PaylukAPIUnavailable,
            TimeoutError,
            httpx.HTTPError,
        ):
            # No approval is issued for missing, conflicting or unavailable facts.
            # Existing bounded orchestration retains held proceeds and escalates.
            return self._pending(reference, now or utcnow())
        finally:
            if api is not None and self.adapter is None:
                await api.close()

    async def submit(self, submission: Submission, *, now=None):
        return await self._execute(submission.reference, submission, now=now)

    async def lookup(self, reference: str, *, now=None):
        return await self._execute(reference, now=now)


ADAPTERS["payluk"] = PaylukReleaseAdapter()
