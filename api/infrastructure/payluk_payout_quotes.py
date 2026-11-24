"""Unexecuted intents quote actual fees; only explicit consent reserves proceeds."""

from datetime import timedelta
from uuid import UUID, uuid4

import httpx
from sqlalchemy import select

from api.infrastructure import payluk_budget as budget
from api.infrastructure import payluk_seller_bank as banks
from api.infrastructure.jobs.models import utcnow
from api.infrastructure.payluk import provider_environment
from api.infrastructure.payluk_api import PaylukAPIUnavailable, StagingAPI
from api.infrastructure.payluk_crypto import seal
from api.infrastructure.payluk_json import canonical
from api.infrastructure.payluk_models import PaylukCustomerBinding
from api.infrastructure.payluk_order_bindings import credential_scope
from api.infrastructure.payluk_payout_quote_models import PaylukPayoutQuote as Quote
from api.infrastructure.payluk_persistence import staging_config
from api.modules.buyer_wallet.contracts import withdrawal
from api.modules.catalog.precision import MAX_MONEY
from api.modules.commerce import ledger, payouts
from api.modules.commerce.fulfilment import merchant_store
from api.modules.commerce.payout_models import PayoutRequest
from api.modules.commerce.service import reject
from api.v1.database.db import SessionLocal


def bank_context(db, user, config):
    store = merchant_store(db, user)
    banks.configure(config)
    state = banks.status(db, user, config)
    if not state.get("withdrawals_enabled"):
        reject(state.get("message") or "Confirm payout eligibility first", 409)
    bank = banks.latest(db, store.id, user.id)
    if (
        not bank
        or bank.state != "confirmed"
        or bank.expires_at <= utcnow()
        or bank.credential_scope != credential_scope(config)
    ):
        reject("Confirm your current payout bank account first", 409)
    binding = db.get(PaylukCustomerBinding, bank.binding_id)
    if not binding or binding.state != "verified" or not binding.customer_id:
        reject("Your payment profile needs review", 409)
    return store, bank, binding.customer_id, banks.details(bank, config)


def version(row):
    return ledger.digest(
        [
            str(row.id),
            row.reference,
            str(row.bank_id),
            row.credential_scope,
            row.amount_minor,
            row.fee_minor,
            row.provider_id,
            row.expires_at.isoformat(),
        ]
    )


def view(db, row, user):
    available = int(ledger.merchant_summary(db, user).get("available_minor") or 0)
    debit = row.amount_minor + row.fee_minor if row.fee_minor is not None else None
    return {
        "id": str(row.id),
        "state": row.state,
        "bank_net_minor": str(row.amount_minor),
        "fee_minor": str(row.fee_minor) if row.fee_minor is not None else None,
        "amount_minor": str(debit) if debit is not None else None,
        "available_minor": str(available),
        "expires_at": row.expires_at,
        "quote_version": row.version,
        "confirmation_required": (
            row.state == "quoted"
            and row.expires_at > utcnow()
            and debit is not None
            and debit <= available
        ),
        "expired": row.expires_at <= utcnow(),
    }


def owned(db, user, quote_id):
    store = merchant_store(db, user)
    row = db.get(Quote, quote_id, with_for_update=True, populate_existing=True)
    if not row or row.store_id != store.id or row.user_id != user.id:
        reject("Payout quote unavailable", 404)
    return row


async def prepare(
    db,
    user,
    client_id,
    amount_minor,
    config,
    *,
    quote_id=None,
    api=None,
    session_factory=SessionLocal,
):
    store, bank, customer_id, bank_details = bank_context(db, user, config)
    payouts.gate(db, store.id)
    row = (
        owned(db, user, quote_id)
        if quote_id
        else db.scalar(
            select(Quote).where(
                Quote.store_id == store.id, Quote.client_id == client_id
            )
        )
    )
    if row and (
        row.amount_minor != amount_minor
        or row.bank_id != bank.id
        or row.credential_scope != credential_scope(config)
    ):
        reject("This quote request changed. Request a fresh quote", 409)
    if row and (row.state != "unknown" or row.expires_at <= utcnow()):
        return view(db, row, user)
    if not 100000 <= amount_minor <= MAX_MONEY:
        reject("Minimum bank withdrawal is ₦1,000, plus the provider fee", 422)
    if payouts.unresolved_store(db, store.id):
        reject(
            "Resolve payout reconciliation before requesting another withdrawal", 409
        )
    if amount_minor > int(
        ledger.merchant_summary(db, user).get("available_minor") or 0
    ):
        reject("Bank amount exceeds available proceeds before fees", 409)
    lease, _due = budget.reserve(db, config)
    if not lease:
        reject("Provider checks are paced. Check this quote again shortly", 429)
    creating = row is None
    if creating:
        now, ident = utcnow(), uuid4()
        row = Quote(
            id=ident,
            store_id=store.id,
            user_id=user.id,
            bank_id=bank.id,
            client_id=client_id,
            reference="mpq-" + ident.hex,
            credential_scope=credential_scope(config),
            state="unknown",
            amount_minor=amount_minor,
            created_at=now,
            expires_at=min(bank.expires_at, now + timedelta(minutes=10)),
        )
        db.add(row)
    ident, reference = row.id, row.reference
    # Commit the creation fence and account lease BEFORE any provider call.
    db.commit()
    client = api or StagingAPI(
        staging_config(config, "PAYLUK_STAGING_SELLER_BANK_ENABLED")
    )
    data, error = None, None
    try:
        if creating:
            data = (
                await client.create_withdrawal(
                    customer_id=customer_id,
                    amount_minor=amount_minor,
                    bank_code=bank_details["bankCode"],
                    account_number=bank_details["accountNumber"],
                    account_name=bank_details["accountName"],
                    bank_name=bank_details["bankName"],
                    reference=reference,
                )
            ).data
        else:
            data = (await client.transaction(reference, customer_id=customer_id)).data
    except (PaylukAPIUnavailable, TimeoutError, httpx.HTTPError, ValueError) as exc:
        error = exc
    finally:
        if api is None:
            await client.close()
        budget.release(
            session_factory, config, lease, retry_after=getattr(error, "retry_after", 0)
        )
    row = owned(db, user, ident)
    if row.state == "unknown" and data is not None:
        try:
            provider_id, fee, state = withdrawal(
                data,
                reference=row.reference,
                customer_id=customer_id,
                bank=bank_details,
                amount_minor=row.amount_minor,
                merchant_id=config.PAYLUK_MERCHANT_ID,
                environment=provider_environment(config),
            )
            if state != "pending" or row.amount_minor + fee > MAX_MONEY:
                raise ValueError("A quote must be unexecuted and exact")
            row.provider_id, row.fee_minor = provider_id, fee
            row.version = version(row)
            row.encrypted_record = seal(
                canonical(data).encode(),
                f"payluk:payout-quote:{row.id}:{row.version}",
                config,
            )
            row.state = "quoted"
        except (ValueError, TypeError, KeyError):
            row.state = "review"
    db.commit()
    return view(db, row, user)


def confirm(db, user, quote_id, quote_version, client_id, acknowledged, config):
    store = merchant_store(db, user)
    payouts.gate(db, store.id)
    row = owned(db, user, quote_id)
    if row.payout_id:
        payout = db.get(PayoutRequest, row.payout_id)
        if (
            payout.client_id != client_id
            or row.version != quote_version
            or not acknowledged
        ):
            reject("Payout confirmation changed", 409)
        return payouts.dto(payout)
    _, bank, _, _ = bank_context(db, user, config)
    now = utcnow()
    if (
        acknowledged is not True
        or row.state != "quoted"
        or row.expires_at <= now
        or row.bank_id != bank.id
        or row.credential_scope != credential_scope(config)
        or row.version != quote_version
        or row.version != version(row)
    ):
        reject("This quote expired or changed. Review a fresh quote", 409)
    gross = row.amount_minor + row.fee_minor
    quote = payouts.TrustedPayoutQuote(
        store_id=store.id,
        provider="payluk",
        beneficiary_token=f"payluk:bank:{bank.id}",
        quote_id="payluk:quote:" + str(row.id),
        amount_minor=gross,
        fee_minor=row.fee_minor,
        bank_net_minor=row.amount_minor,
        min_amount_minor=100000,
        max_amount_minor=MAX_MONEY,
        currency="NGN",
        issued_at=row.created_at,
        expires_at=row.expires_at,
    )
    result = payouts.request(
        db,
        user,
        payouts.Request(client_id=client_id, amount_minor=gross),
        quote,
        now=now,
        provider_reference=row.reference,
    )
    row.payout_id, row.state = UUID(result["id"]), "consumed"
    db.flush()
    return result
