"""Synthetic finance adapter for the isolated browser process only; no network IO."""

from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import select

from api.infrastructure.jobs.models import utcnow
from api.modules.commerce import refund_bank as bank
from api.modules.commerce import refund_execution as core
from api.modules.commerce.dispute_models import DisputeItem
from api.modules.commerce.ledger_models import LedgerItem
from api.v1.database.db import SessionLocal
from api.v1.utils.config import settings

PROFILE = "synthetic_browser"


class Banks:
    provider = PROFILE

    async def banks(self):
        return [{"code": "001", "name": "Synthetic Bank"}]

    async def resolve(self, code, number, reference):
        assert code == "001"
        return bank.Resolution(
            PROFILE,
            code,
            number,
            "Synthetic Buyer",
            "synthetic-beneficiary-" + core.ledger.digest([code, number]),
            "synthetic-no-network-resolution",
        )


class Payments:
    provider = PROFILE

    async def quote(self, plan, reference):
        parts = []
        with SessionLocal() as db:
            assert db.bind.url.database == "backend_verify"
            for line in plan["items"]:
                item = db.get(LedgerItem, UUID(line["item_id"]))
                assert (
                    item.provider_fee_minor
                    == item.buyer_tax_minor
                    == item.seller_tax_minor
                    == 0
                )
                need = line["amount_minor"]
                for account, amount in [
                    ("commission_pending", line["commission_reversal_minor"]),
                    ("fulfilment_pending", line["delivery_minor"]),
                ]:
                    if amount:
                        parts.append(
                            core.Funding(
                                item_id=item.id, account=account, amount_minor=amount
                            )
                        )
                        need -= amount
                for account in ["seller_disputed", "seller_held", "seller_available"]:
                    if account == "seller_disputed":
                        held = (
                            db.get(DisputeItem, (UUID(plan["source_id"]), item.id))
                            if plan["source_kind"] == "dispute"
                            else None
                        )
                        cap = held.held_minor if held else 0
                    else:
                        cap = need
                    amount = min(
                        need,
                        cap,
                        core.balance(db, item.id, account)
                        - core.reserved(db, item.id, account),
                    )
                    if amount > 0:
                        parts.append(
                            core.Funding(
                                item_id=item.id, account=account, amount_minor=amount
                            )
                        )
                        need -= amount
                assert need == 0, "Synthetic fixture needs real ledger funding"
        return core.Quote(
            provider=PROFILE,
            currency="NGN",
            source_version=UUID(plan["version"]),
            amount_minor=plan["amount_minor"],
            fee_minor=0,
            funding=parts,
            provider_fees_refundable=False,
            expires_at=utcnow() + timedelta(minutes=5),
            evidence_reference=str(uuid4()),
        )

    async def submit(self, request):
        return await self.lookup(request.reference)

    async def lookup(self, reference):
        with SessionLocal() as db:
            row = db.scalar(
                select(core.RefundOperation).where(
                    core.RefundOperation.reference == reference,
                    core.RefundOperation.provider == PROFILE,
                )
            )
            assert row and row.submitted_at
            token = bank.secret(db.get(core.RefundBank, row.bank_id))[
                "beneficiary_token"
            ]
            return core.Result(
                provider=PROFILE,
                currency="NGN",
                reference=reference,
                event_id=str(uuid4()),
                external_operation_id="synthetic-refund-" + row.id.hex,
                outcome="succeeded",
                amount_minor=row.amount_minor,
                bank_net_minor=row.amount_minor,
                beneficiary_digest=core.ledger.digest(token),
                observed_at=utcnow(),
            )


def install():
    with SessionLocal() as db:
        assert (
            db.bind.url.database == "backend_verify" and settings.ENVIRONMENT == "test"
        )
    bank.ADAPTERS[PROFILE] = Banks()
    core.ADAPTERS[PROFILE] = Payments()
