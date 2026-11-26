"""Buyer-owned refund cash, conservative reservations and exact fee consent.

All mutations serialize on the buyer row. Provider I/O belongs outside these
transactions. Public DTOs contain deliberately public references, never IDs.
"""

import hashlib
import hmac
import json
from datetime import timedelta
from uuid import uuid4

from sqlalchemy import func, select

from api.infrastructure.jobs import service as jobs
from api.infrastructure.jobs.models import utcnow
from api.infrastructure.payluk import provider_environment
from api.infrastructure.payluk_crypto import open_payload
from api.infrastructure.payluk_models import PaylukCustomerBinding
from api.infrastructure.payluk_order_bindings import credential_scope
from api.infrastructure.payluk_persistence import (
    eligible_user,
    profile_digest,
    user_profile,
)
from api.modules.commerce.service import reject
from api.v1.app.user.models.user_model import User

from .contracts import digest
from .models import WalletBank, WalletCredit, WalletRefund, WalletWithdrawal

ACTIVE = {
    "quoting",
    "quote_unknown",
    "quoted",
    "confirmed",
    "submitting",
    "unknown",
    "pending",
    "review",
    "succeeded",
}


def owner(db, buyer_id, *, historical=False):
    user = db.scalar(
        select(User)
        .where(User.id == buyer_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not user or (not historical and not eligible_user(user)):
        reject("Buyer wallet unavailable", 403)
    return user


def retain_observation(db, row, phase, data, config):
    from api.infrastructure.payluk_crypto import seal
    from api.infrastructure.payluk_json import canonical

    from .models import WalletObservation

    obs = WalletObservation(
        id=uuid4(), phase=phase, record_digest=digest(data), encrypted_record=""
    )
    if isinstance(row, WalletWithdrawal):
        obs.withdrawal_id = row.id
    else:
        obs.refund_id = row.id
    obs.encrypted_record = seal(
        canonical(data).encode(),
        f"payluk:wallet-observation:v1:{obs.id}:{row.id}:{row.credential_scope}:{phase}:{obs.record_digest}",
        config,
    )
    db.add(obs)


def binding(db, user, config):
    row = db.scalar(
        select(PaylukCustomerBinding).where(
            PaylukCustomerBinding.user_id == user.id,
            PaylukCustomerBinding.environment == provider_environment(config),
            PaylukCustomerBinding.merchant_id == config.PAYLUK_MERCHANT_ID,
        )
    )
    if (
        not row
        or row.state != "verified"
        or row.profile_digest != profile_digest(user_profile(user), user.id, config)
    ):
        reject("Verify your payment-provider profile before withdrawing", 409)
    return row


def expire_quotes(db, buyer_id, *, now=None):
    now = now or utcnow()
    for row in db.scalars(
        select(WalletWithdrawal).where(
            WalletWithdrawal.buyer_id == buyer_id,
            WalletWithdrawal.state.in_({"quoting", "quote_unknown", "quoted"}),
            WalletWithdrawal.confirmed_at.is_(None),
            WalletWithdrawal.submitted_at.is_(None),
            (
                WalletWithdrawal.lease_until.is_(None)
                | (WalletWithdrawal.lease_until <= now)
            ),
            WalletWithdrawal.expires_at <= now,
        )
    ):
        row.state = "expired"
    db.flush()


def totals(db, buyer_id, config):
    scope = credential_scope(config)
    credits = db.scalar(
        select(func.coalesce(func.sum(WalletCredit.amount_minor), 0))
        .join(WalletRefund, WalletRefund.id == WalletCredit.refund_id)
        .where(
            WalletCredit.buyer_id == buyer_id, WalletRefund.credential_scope == scope
        )
    )
    from .funding_models import RefundFunding

    supplementary = (
        db.scalar(
            select(func.coalesce(func.sum(RefundFunding.amount_minor), 0)).where(
                RefundFunding.buyer_id == buyer_id,
                RefundFunding.credential_scope == scope,
                RefundFunding.state == "credited",
            )
        )
        or 0
    )
    credits += supplementary
    holds = int(
        db.scalar(
            select(func.coalesce(func.sum(RefundFunding.amount_minor), 0)).where(
                RefundFunding.buyer_id == buyer_id,
                RefundFunding.credential_scope == scope,
                RefundFunding.reconciliation_required_at.is_not(None),
            )
        )
        or 0
    )
    reserved = db.scalar(
        select(func.coalesce(func.sum(WalletWithdrawal.reserved_minor), 0)).where(
            WalletWithdrawal.buyer_id == buyer_id,
            WalletWithdrawal.credential_scope == scope,
            WalletWithdrawal.state.in_(ACTIVE),
        )
    )
    pending = db.scalar(
        select(
            func.coalesce(
                func.sum(WalletRefund.expected_minor - WalletRefund.credited_minor), 0
            )
        ).where(
            WalletRefund.buyer_id == buyer_id, WalletRefund.credential_scope == scope
        )
    )
    from api.modules.commerce.store_credit_models import StoreCredit

    elected_credit = db.scalar(
        select(func.coalesce(func.sum(StoreCredit.amount_minor), 0))
        .join(WalletRefund, StoreCredit.refund_id == WalletRefund.id)
        .where(
            WalletRefund.buyer_id == buyer_id, WalletRefund.credential_scope == scope
        )
    )
    pending -= elected_credit + supplementary
    if pending < 0:
        reject("Refund and store credit require reconciliation", 409)
    if reserved > credits - holds:
        reject("Wallet requires financial reconciliation", 409)
    return {
        "currency": "NGN",
        "available_minor": int(credits - reserved - holds),
        "reconciliation_hold_minor": holds,
        "reserved_or_withdrawn_minor": int(reserved),
        "credited_minor": int(credits),
        "refund_pending_minor": int(pending),
        "same_store_credit_issued_minor": int(elected_credit),
        "minimum_bank_amount_minor": 100000,
        "custodian": "Payluk",
        "withdrawal_fee_paid_by": "buyer",
    }


def bank_aad(row):
    return f"payluk:wallet-bank:v1:{row.id}:{row.buyer_id}:{row.binding_id}:{row.credential_scope}:{row.fingerprint}"


def bank_secret(row, config):
    return json.loads(open_payload(row.ciphertext, bank_aad(row), config))


def private_digest(value, config):
    from api.infrastructure.payluk_json import canonical

    key = config.PAYLUK_PROFILE_BINDING_KEY.get_secret_value()
    if len(key) < 32:
        raise ValueError("Wallet profile binding is unavailable")
    return hmac.new(key.encode(), canonical(value).encode(), hashlib.sha256).hexdigest()


def latest_bank(db, buyer_id, config):
    return db.scalar(
        select(WalletBank.id)
        .where(
            WalletBank.buyer_id == buyer_id,
            WalletBank.credential_scope == credential_scope(config),
        )
        .order_by(WalletBank.created_at.desc(), WalletBank.id.desc())
        .limit(1)
    )


def quote_version(row):
    return digest(
        [
            str(row.id),
            row.reference,
            row.amount_minor,
            row.fee_minor,
            row.bank_digest,
            str(row.binding_id),
            row.credential_scope,
            row.expires_at.isoformat(),
        ]
    )


def dto(row, *, now=None):
    now = now or utcnow()
    return {
        "reference": row.reference,
        "state": row.state,
        "bank_amount_minor": row.amount_minor,
        "withdrawal_fee_minor": row.fee_minor,
        "wallet_debit_minor": row.amount_minor + row.fee_minor
        if row.fee_minor is not None
        else None,
        "quote_version": row.quote_version,
        "quote_expires_at": row.expires_at,
        "confirmation_required": row.state == "quoted" and row.expires_at > now,
        "paid_at": row.paid_at,
        "message": "Check with support before retrying this withdrawal."
        if row.state == "review"
        else "The withdrawal amount and its quoted fee were returned to your wallet."
        if row.state in {"failed", "reversed"}
        else None,
    }


def request_withdrawal(
    db, user_id, *, bank_id, client_id, amount_minor, config, now=None
):
    now = now or utcnow()
    user = owner(db, user_id)
    current = binding(db, user, config)
    scope = credential_scope(config)
    old = db.scalar(
        select(WalletWithdrawal).where(
            WalletWithdrawal.buyer_id == user_id,
            WalletWithdrawal.client_id == client_id,
        )
    )
    if old:
        if (old.amount_minor, old.bank_id, old.credential_scope) != (
            amount_minor,
            bank_id,
            scope,
        ):
            reject("This withdrawal request changed", 409)
        return dto(old, now=now)
    if type(amount_minor) is not int or amount_minor < 100000:
        reject("The minimum bank withdrawal is ₦1,000, plus the quoted fee", 422)
    bank = db.get(WalletBank, bank_id)
    if (
        not bank
        or bank.buyer_id != user_id
        or bank.binding_id != current.id
        or bank.credential_scope != scope
    ):
        reject("Bank account unavailable", 404)
    if bank.state != "confirmed" or bank.expires_at <= now:
        reject("Verify and confirm your bank account again", 409)
    if bank.id != latest_bank(db, user_id, config):
        reject("Review your latest bank-account check before withdrawing", 409)
    expire_quotes(db, user_id, now=now)
    available = totals(db, user_id, config)["available_minor"]
    if amount_minor > available:
        reject("Your available wallet balance is insufficient", 409)
    row = WalletWithdrawal(
        id=uuid4(),
        reference="MW" + uuid4().hex[:28],
        buyer_id=user_id,
        binding_id=current.id,
        bank_id=bank.id,
        client_id=client_id,
        credential_scope=scope,
        bank_digest=private_digest(bank_secret(bank, config), config),
        amount_minor=amount_minor,
        reserved_minor=available,
        state="quoting",
        expires_at=now + timedelta(minutes=10),
        next_at=now,
    )
    db.add(row)
    db.flush()
    # Reserve the whole currently available balance until the provider quotes
    # the fee. Another request cannot spend the unknown fee allowance.
    row.event_id = jobs.enqueue(
        db, "buyer_wallet.withdraw", {"withdrawal_id": row.id}
    ).id
    return dto(row, now=now)


def confirm(
    db, user_id, reference, *, client_id, version, acknowledged, config, now=None
):
    now = now or utcnow()
    user = owner(db, user_id)
    totals(db, user_id, config)
    current = binding(db, user, config)
    row = db.scalar(
        select(WalletWithdrawal).where(
            WalletWithdrawal.buyer_id == user_id,
            WalletWithdrawal.reference == reference,
        )
    )
    if not row:
        reject("Withdrawal unavailable", 404)
    if row.confirmation_id:
        if (
            row.confirmation_id != client_id
            or version != row.quote_version
            or acknowledged is not True
        ):
            reject("Withdrawal confirmation changed", 409)
        return dto(row, now=now)
    bank = db.get(WalletBank, row.bank_id)
    if (
        acknowledged is not True
        or row.state != "quoted"
        or row.expires_at <= now
        or row.quote_version != version
        or version != quote_version(row)
        or row.binding_id != current.id
        or row.credential_scope != credential_scope(config)
        or bank.state != "confirmed"
        or bank.id != latest_bank(db, user_id, config)
        or bank.expires_at <= now
        or private_digest(bank_secret(bank, config), config) != row.bank_digest
    ):
        reject("This quote expired or changed. Request and review a fresh quote", 409)
    row.confirmation_id, row.confirmed_at, row.state = client_id, now, "confirmed"
    row.next_at = now
    row.event_id = jobs.enqueue(
        db, "buyer_wallet.withdraw", {"withdrawal_id": row.id}
    ).id
    db.flush()
    return dto(row, now=now)
