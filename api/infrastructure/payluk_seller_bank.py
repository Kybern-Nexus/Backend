"""Merchant bank resolution and bank-only payout eligibility; no identity KYC claim."""

import hashlib
import hmac
import json
import re
from dataclasses import dataclass
from datetime import timedelta
from typing import Literal
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from api.infrastructure import payluk_budget as budget
from api.infrastructure.jobs.models import utcnow
from api.infrastructure.payluk import provider_environment
from api.infrastructure.payluk_api import StagingAPI
from api.infrastructure.payluk_crypto import keyring, open_payload, seal
from api.infrastructure.payluk_customers import CustomerProfile
from api.infrastructure.payluk_json import canonical
from api.infrastructure.payluk_models import PaylukCustomerBinding
from api.infrastructure.payluk_order_bindings import credential_scope
from api.infrastructure.payluk_persistence import (
    eligible_user,
    onboard_customer,
    profile_digest,
    staging_config,
    user_profile,
)
from api.infrastructure.payluk_seller_bank_models import (
    PaylukBankDirectory,
    PaylukSellerProfileConsent,
)
from api.infrastructure.payluk_seller_bank_models import PaylukSellerBank as Bank
from api.infrastructure.payluk_seller_bank_models import PaylukSellerBankAudit as Audit
from api.modules.commerce.fulfilment import merchant_store
from api.modules.commerce.service import reject
from api.v1.app.user.models.user_model import User

CONSENT = "martsplaza-seller-payluk-profile-v1"
BANK_NOTICE = "martsplaza-seller-payluk-bank-v1"


class Resolve(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: UUID
    bank_code: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,32}$")
    account_number: str = Field(pattern=r"^[0-9]{10}$", repr=False)
    owner_type: Literal["individual", "business"] = "individual"
    sharing_acknowledged: StrictBool
    notice_version: Literal["martsplaza-seller-payluk-bank-v1"]


class BankAPI(StagingAPI):
    async def banks(self):
        return await self._request("GET", "/v1/payment/bank-list")

    async def resolve(self, customer_id, code, number):
        return await self._request(
            "POST",
            "/v1/payment/verify-account",
            customer_id=customer_id,
            json={"bankCode": code, "accountNumber": number},
        )


def configure(config):
    provider = staging_config(config, "PAYLUK_STAGING_SELLER_BANK_ENABLED")
    staging_config(config, "PAYLUK_STAGING_RECONCILIATION_ENABLED")
    keyring(config)
    if len(config.PAYLUK_PROFILE_BINDING_KEY.get_secret_value()) < 32:
        raise ValueError("Bank setup unavailable")
    return provider


def owner(db, user_id):
    user = db.scalar(
        select(User)
        .where(User.id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not eligible_user(user):
        reject("Merchant account unavailable", 403)
    return user, merchant_store(db, user)


def customer(db, user, config):
    row = db.scalar(
        select(PaylukCustomerBinding).where(
            PaylukCustomerBinding.user_id == user.id,
            PaylukCustomerBinding.environment == provider_environment(config),
            PaylukCustomerBinding.merchant_id == config.PAYLUK_MERCHANT_ID,
        )
    )
    try:
        valid = (
            row
            and row.state == "verified"
            and row.profile_digest
            == profile_digest(user_profile(user), user.id, config)
        )
    except (ValueError, AttributeError):
        valid = False
    if not valid:
        reject("Set up your payment profile before adding a payout account", 409)
    return row


def fingerprint(value, config):
    return hmac.new(
        config.PAYLUK_PROFILE_BINDING_KEY.get_secret_value().encode(),
        canonical(value).encode(),
        hashlib.sha256,
    ).hexdigest()


def aad(row):
    return f"payluk:seller-bank:v1:{row.id}:{row.store_id}:{row.user_id}:{row.binding_id}:{row.credential_scope}:{row.profile_digest}:{row.fingerprint}"


def details(row, config):
    return json.loads(open_payload(row.ciphertext, aad(row), config))


def latest(db, store_id, user_id):
    return db.scalar(
        select(Bank)
        .where(Bank.store_id == store_id, Bank.user_id == user_id)
        .order_by(Bank.created_at.desc(), Bank.id.desc())
        .limit(1)
    )


def audit(db, row, kind, reason=None):
    db.add(Audit(bank_id=row.id, actor_id=row.user_id, kind=kind, reason=reason))


def dto(row, config, *, current=True):
    value = details(row, config)
    return {
        "id": str(row.id),
        "state": row.state,
        "owner_type": row.owner_type,
        "account_name": value.get("accountName"),
        "account_last_four": value["accountNumber"][-4:],
        "bank_name": value["bankName"],
        "expired": row.expires_at <= utcnow(),
        "current": current,
        "confirmed_at": row.confirmed_at,
        "bank_verified": bool(
            current and row.state == "confirmed" and row.expires_at > utcnow()
        ),
        "kyc_approved": False,
    }


def status(db, user, config):
    store = merchant_store(db, user)
    result = {
        "store_name": store.store_name,
        "status": "verification_unavailable",
        "withdrawals_enabled": False,
        "verification_available": False,
        "identity_verification_available": False,
        "identity_verification_required": False,
        "identity_verified": False,
        "business_verification_required": False,
        "payout_eligibility_policy": "payluk_bank_resolution_v1",
        "bank_setup_available": False,
        "bank_configured": False,
        "review_kind": None,
        "profile_ready": False,
        "profile_phone_required": not bool(user.phone),
        "profile_enrollment_available": False,
        "bank": None,
        "message": "Payout bank verification is unavailable. No identity or business verification is claimed.",
    }
    if not config.PAYLUK_STAGING_SELLER_BANK_ENABLED:
        return result
    configure(config)
    result["profile_enrollment_available"] = config.PAYLUK_STAGING_ONBOARDING_ENABLED
    try:
        binding = customer(db, user, config)
    except HTTPException:
        result["message"] = (
            "Set up your payment profile to continue with payout bank details. Withdrawals remain unavailable."
        )
        return result
    result.update(
        profile_ready=True,
        verification_available=True,
        bank_setup_available=True,
        status="verification_incomplete",
        message="Resolve and confirm your bank account to meet Payluk's launch payout requirement. Identity documents and CAC verification are not required for launch withdrawals.",
    )
    row = latest(db, store.id, user.id)
    if row:
        current = (
            row.credential_scope == credential_scope(config)
            and row.profile_digest == binding.profile_digest
        )
        result["bank"] = dto(
            row,
            config,
            current=current,
        )
        if (
            current
            and row.state == "confirmed"
            and row.expires_at > utcnow()
            and binding.state == "verified"
        ):
            result["bank_configured"] = True
            from api.modules.commerce import payouts
            from api.modules.commerce.payout_models import EligibilityAttestation
            from api.modules.commerce.payouts import TrustedEligibility

            beneficiary_token = f"payluk:bank:{row.id}"
            # Serialize first assessments so concurrent status/quote requests
            # cannot reuse the same event ID with different assessment times.
            payouts.gate(db, store.id)
            now = utcnow()
            latest_fact = db.scalar(
                select(EligibilityAttestation)
                .where(
                    EligibilityAttestation.store_id == store.id,
                    EligibilityAttestation.provider == "payluk",
                )
                .order_by(EligibilityAttestation.observed_at.desc())
                .limit(1)
            )
            if (
                latest_fact
                and latest_fact.facts.get("revoked") is True
                or payouts.unresolved_store(db, store.id)
            ):
                result.update(
                    status="review_required",
                    review_kind="account_review"
                    if latest_fact and latest_fact.facts.get("revoked") is True
                    else "financial_reconciliation",
                    message="Your bank account is confirmed. MartsPlaza needs to review a payment or account record before payouts can continue. No additional identity or business verification is required here. Contact MartsPlaza support for help with this review.",
                )
                return result
            active_attestation = payouts.eligibility(
                db, store.id, "payluk", beneficiary_token, now=now
            )
            if not active_attestation:
                obs_time = now
                attestation_event_id = f"payluk:bank-policy:v1:{row.id}"
                fact = TrustedEligibility(
                    store_id=store.id,
                    provider="payluk",
                    beneficiary_token=beneficiary_token,
                    event_id=attestation_event_id,
                    observed_at=obs_time,
                    expires_at=row.expires_at,
                    kyc_verified=False,
                    bank_verified=True,
                    revoked=False,
                    eligibility_policy="payluk_bank_resolution_v1",
                )
                payouts.attest(db, fact, now=now)

            result.update(
                status="ready",
                withdrawals_enabled=True,
                beneficiary_token=beneficiary_token,
                message="Bank account resolved and confirmed. You can review withdrawal fees and request a payout from eligible available proceeds. This does not verify your identity or business.",
            )
            result["bank"]["bank_verified"] = True
    return result


def _reserve(factory, config):
    with factory.begin() as db:
        return budget.reserve(db, config)


def _directory(factory, config):
    with factory() as db:
        row = db.get(PaylukBankDirectory, credential_scope(config))
        return row.entries if row and row.expires_at > utcnow() else None


def _save_directory(factory, config, rows):
    with factory.begin() as db:
        row = db.get(
            PaylukBankDirectory, credential_scope(config), with_for_update=True
        )
        if not row:
            row = PaylukBankDirectory(credential_scope=credential_scope(config))
            db.add(row)
        row.entries = rows
        row.expires_at = utcnow() + timedelta(hours=1)


async def banks(factory, actor_id, config, *, api=None):
    provider = configure(config)

    def authorized():
        with factory.begin() as db:
            user, _ = owner(db, actor_id)
            customer(db, user, config)

    await run_in_threadpool(authorized)
    cached = await run_in_threadpool(_directory, factory, config)
    if cached is not None:
        return cached
    lease, due = await run_in_threadpool(_reserve, factory, config)
    if not lease:
        reject("Bank checks are busy. Try again shortly", 429)
    client = api or BankAPI(provider)
    error = None
    try:
        data = await client.banks()
        if not isinstance(data, list) or not 0 < len(data) <= 1000:
            raise ValueError()
        rows = []
        seen_codes = set()
        for b in data:
            if (
                not isinstance(b, dict)
                or not isinstance(b.get("name"), str)
                or not 1 <= len(b["name"]) <= 200
                or not b["name"].isprintable()
                or not isinstance(b.get("code"), str)
                or not re.fullmatch(r"[a-zA-Z0-9_-]{1,32}", b["code"])
            ):
                raise ValueError()
            if b["code"] in seen_codes:
                continue
            seen_codes.add(b["code"])
            rows.append({"code": b["code"], "name": b["name"]})
        await run_in_threadpool(_save_directory, factory, config, rows)
        return rows
    except Exception as exc:
        error = exc
        reject("Bank list unavailable. Please try again later", 503)
    finally:
        if api is None:
            await client.close()
        await run_in_threadpool(
            budget.release,
            factory,
            config,
            lease,
            retry_after=getattr(error, "retry_after", 0),
        )


@dataclass(frozen=True, repr=False)
class Claim:
    bank_id: UUID
    actor_id: UUID
    token: UUID
    customer_id: str
    bank_code: str
    account_number: str
    lease: object


def _begin(factory, actor_id, body, config):
    if body.sharing_acknowledged is not True:
        reject("Confirm the bank-details sharing notice", 422)
    with factory.begin() as db:
        user, store = owner(db, actor_id)
        binding = customer(db, user, config)
        digest = fingerprint([body.model_dump(mode="json"), str(binding.id)], config)
        row = db.scalar(
            select(Bank)
            .where(Bank.store_id == store.id, Bank.client_id == body.client_id)
            .with_for_update()
        )
        if row:
            if (
                row.user_id != actor_id
                or row.fingerprint != digest
                or row.credential_scope != credential_scope(config)
            ):
                reject("This bank request changed", 409)
            if row.expires_at <= utcnow() or row.state == "review":
                reject("Start a fresh bank-account check", 409)
            if row.state in {"resolved", "confirmed"}:
                return dto(
                    row, config, current=latest(db, store.id, actor_id).id == row.id
                )
            if row.lease_until and row.lease_until > utcnow():
                reject("This bank check is already in progress", 409)
            if row.attempts >= 3:
                reject("Start a fresh bank-account check", 409)
        directory = db.get(PaylukBankDirectory, credential_scope(config))
        matches = (
            [b for b in directory.entries if b["code"] == body.bank_code]
            if directory and directory.expires_at > utcnow()
            else []
        )
        if len(matches) != 1:
            reject("Reload and select a current bank before verifying", 409)
        lease, due = budget.reserve(db, config)
        if not lease:
            reject("Bank checks are busy. Try again shortly", 429)
        if not row:
            row = Bank(
                id=uuid4(),
                store_id=store.id,
                user_id=actor_id,
                binding_id=binding.id,
                merchant_id=config.PAYLUK_MERCHANT_ID,
                credential_scope=credential_scope(config),
                profile_digest=binding.profile_digest,
                client_id=body.client_id,
                fingerprint=digest,
                owner_type=body.owner_type,
                notice_version=BANK_NOTICE,
                state="resolving",
                attempts=0,
                expires_at=utcnow()
                + timedelta(seconds=config.PAYLUK_SELLER_BANK_TTL_SECONDS),
            )
            row.ciphertext = seal(
                canonical(
                    {
                        "bankCode": body.bank_code,
                        "accountNumber": body.account_number,
                        "bankName": matches[0]["name"],
                    }
                ).encode(),
                aad(row),
                config,
            )
            db.add(row)
            db.flush()
            audit(db, row, "requested")
        row.attempts += 1
        row.claim_id = uuid4()
        row.lease_until = utcnow() + timedelta(
            seconds=config.PAYLUK_VERIFICATION_LEASE_SECONDS
        )
        return Claim(
            row.id,
            actor_id,
            row.claim_id,
            binding.customer_id,
            body.bank_code,
            body.account_number,
            lease,
        )


def _finish(factory, claim, data, config):
    with factory.begin() as db:
        user, store = owner(db, claim.actor_id)
        row = db.get(Bank, claim.bank_id, with_for_update=True)
        if not row or row.store_id != store.id or row.claim_id != claim.token:
            reject("Bank check changed. Reload its status", 409)
        row.claim_id = row.lease_until = None
        if data is None:
            row.reason = "provider_unavailable"
            audit(db, row, "unavailable", row.reason)
            return None
        value = details(row, config)
        try:
            binding = customer(db, user, config)
        except HTTPException:
            binding = None
        if (
            not binding
            or binding.id != row.binding_id
            or binding.profile_digest != row.profile_digest
            or row.credential_scope != credential_scope(config)
            or latest(db, store.id, user.id).id != row.id
            or not isinstance(data, dict)
            or data.get("accountNumber") != value["accountNumber"]
            or data.get("bankCode") != value["bankCode"]
            or not isinstance(data.get("accountName"), str)
            or not 1 <= len(data["accountName"].strip()) <= 200
            or not data["accountName"].isprintable()
            or ("bankName" in data and data["bankName"] != value["bankName"])
        ):
            row.state, row.reason = "review", "details_require_review"
            audit(db, row, "review", row.reason)
        else:
            value["accountName"] = data["accountName"].strip()
            row.ciphertext = seal(canonical(value).encode(), aad(row), config)
            row.state, row.reason = "resolved", None
            audit(db, row, "resolved")
        db.flush()
        return dto(row, config, current=latest(db, store.id, user.id).id == row.id)


async def resolve(factory, actor_id, body, config, *, api=None):
    provider = configure(config)
    claim = await run_in_threadpool(_begin, factory, actor_id, body, config)
    if isinstance(claim, dict):
        return claim
    client = api or BankAPI(provider)
    data = None
    error = None
    try:
        data = await client.resolve(
            claim.customer_id, claim.bank_code, claim.account_number
        )
    except Exception as exc:
        error = exc
    finally:
        if api is None:
            await client.close()
        await run_in_threadpool(
            budget.release,
            factory,
            config,
            claim.lease,
            retry_after=getattr(error, "retry_after", 0),
        )
    result = await run_in_threadpool(_finish, factory, claim, data, config)
    if result is None:
        reject("Account-name check unavailable. Retry the same details", 503)
    return result


def confirm(db, actor_id, bank_id, acknowledged, config):
    configure(config)
    user, store = owner(db, actor_id)
    binding = customer(db, user, config)
    row = db.get(Bank, bank_id, with_for_update=True)
    if not row or row.user_id != actor_id or row.store_id != store.id:
        reject("Bank details unavailable", 404)
    if (
        acknowledged is not True
        or row.state not in {"resolved", "confirmed"}
        or row.expires_at <= utcnow()
        or latest(db, store.id, user.id).id != row.id
        or row.binding_id != binding.id
        or row.profile_digest != binding.profile_digest
        or row.credential_scope != credential_scope(config)
    ):
        reject("Review the latest resolved account details before confirming", 409)
    if row.state != "confirmed":
        row.state, row.confirmed_at = "confirmed", utcnow()
        audit(db, row, "confirmed")
    db.flush()
    return dto(row, config)


def enroll(
    factory, actor_id, acknowledged, config, *, client_id, phone=None, adapter=None
):
    configure(config)
    if acknowledged is not True:
        reject("Confirm the payment-profile data-sharing notice", 422)
    staging_config(config, "PAYLUK_STAGING_ONBOARDING_ENABLED")
    with factory.begin() as db:
        user, store = owner(db, actor_id)
        if not user.first_name or not user.last_name:
            return {"state": "profile_required"}
        if phone:
            try:
                normalized = CustomerProfile(
                    user.first_name, user.last_name, user.email, phone
                ).phone
            except ValueError:
                reject("Enter a valid Nigerian phone number", 422)
            if user.phone and user_profile(user).phone != normalized:
                reject(
                    "Change your existing contact number through account support before continuing",
                    409,
                )
            if not user.phone:
                user.phone = normalized
        try:
            user_profile(user)
        except ValueError:
            return {"state": "profile_required"}
        old = db.scalar(
            select(PaylukSellerProfileConsent).where(
                PaylukSellerProfileConsent.store_id == store.id,
                PaylukSellerProfileConsent.client_id == client_id,
            )
        )
        if old and (old.user_id != actor_id or old.version != CONSENT):
            reject("Profile consent changed", 409)
        if not old:
            db.add(
                PaylukSellerProfileConsent(
                    store_id=store.id,
                    user_id=actor_id,
                    client_id=client_id,
                    version=CONSENT,
                )
            )
    # The existing onboarding flow makes at most three bounded provider calls.
    # One shared lease covers its whole operation and exceeds those I/O timeouts.
    budget_config = config.model_copy(
        update={
            "PAYLUK_VERIFICATION_LEASE_SECONDS": max(
                90, config.PAYLUK_VERIFICATION_LEASE_SECONDS
            )
        }
    )
    lease, due = _reserve(factory, budget_config)
    if not lease:
        reject("Payment-profile checks are busy. Try again shortly", 429)
    try:
        return onboard_customer(
            factory,
            actor_id=actor_id,
            user_id=actor_id,
            consent_version=CONSENT,
            config=config,
            adapter=adapter,
        )
    finally:
        budget.release(factory, config, lease)
