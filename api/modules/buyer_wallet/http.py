"""Private cookie-authenticated wallet controls; no browser financial facts."""

import json
import re
from datetime import timedelta
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.infrastructure import payluk_budget as budget
from api.infrastructure.identity.http import PRIVATE, check_csrf, current_user
from api.infrastructure.identity.limiting import BrowserRateLimit
from api.infrastructure.jobs.models import utcnow
from api.infrastructure.payluk_crypto import seal
from api.infrastructure.payluk_json import canonical
from api.infrastructure.payluk_order_bindings import credential_scope
from api.modules.commerce.service import reject
from api.v1.database.db import SessionLocal, get_db
from api.v1.utils.config import settings

from . import service
from .models import WalletBank, WalletWithdrawal
from .provider import WalletAPI
from .runner import configure

router = APIRouter(prefix="/api/v1/buyer-wallet", tags=["Buyer refund wallet"])
limit = BrowserRateLimit(times=6, minutes=1)


def enabled():
    try:
        return configure(settings)
    except ValueError:
        reject("Buyer wallet is awaiting payment-provider activation", 503)


def recent(request, action="changing withdrawal details"):
    age = utcnow() - request.state.browser_session.authenticated_at
    if not timedelta(0) <= age <= timedelta(minutes=15):
        reject(f"Sign in again before {action}", 403)


def bank_dto(row):
    value = service.bank_secret(row, settings)
    return {
        "id": str(row.id),
        "state": row.state,
        "account_name": value.get("accountName"),
        "bank_name": value.get("bankName"),
        "account_last_four": value["accountNumber"][-4:],
        "expires_at": row.expires_at,
    }


async def provider_call(call):
    config = enabled()
    with SessionLocal.begin() as db:
        lease, due = budget.reserve(db, settings)
    if not lease:
        reject("Payment-provider checks are busy. Try again shortly", 429)
    api = WalletAPI(config)
    error = None
    try:
        return await call(api)
    except Exception as exc:
        error = exc
        reject("Payment-provider check unavailable. No withdrawal was submitted", 503)
    finally:
        await api.close()
        budget.release(
            SessionLocal, settings, lease, retry_after=getattr(error, "retry_after", 0)
        )


@router.get("")
def overview(
    response: Response, user=Depends(current_user), db: Session = Depends(get_db)
):
    enabled()
    service.owner(db, user.id)
    service.expire_quotes(db, user.id)
    result = service.totals(db, user.id, settings)
    result["withdrawals"] = [
        service.dto(row)
        for row in db.scalars(
            select(WalletWithdrawal)
            .where(
                WalletWithdrawal.buyer_id == user.id,
                WalletWithdrawal.credential_scope == credential_scope(settings),
            )
            .order_by(WalletWithdrawal.created_at.desc())
            .limit(50)
        )
    ]
    bank = db.scalar(
        select(WalletBank)
        .where(
            WalletBank.buyer_id == user.id,
            WalletBank.credential_scope == credential_scope(settings),
            WalletBank.state.in_({"resolved", "confirmed"}),
        )
        .order_by(WalletBank.created_at.desc())
        .limit(1)
    )
    result["bank"] = bank_dto(bank) if bank else None
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.get("/banks", dependencies=[Depends(limit)])
async def banks(response: Response, user=Depends(current_user)):
    rows = await provider_call(lambda api: api.banks())
    result = []
    for row in rows:
        if (
            not isinstance(row, dict)
            or not isinstance(row.get("name"), str)
            or not isinstance(row.get("code"), str)
            or not re.fullmatch(r"[a-zA-Z0-9_-]{1,32}", row["code"])
        ):
            reject("Bank list unavailable", 503)
        result.append({"name": row["name"], "code": row["code"]})
    from redis.exceptions import RedisError

    from api.v1.app.cart.managers.cart_manager import response as cache

    try:
        await cache.set(
            "payluk:wallet-banks:" + credential_scope(settings),
            json.dumps(result),
            ex=3600,
        )
    except RedisError:
        reject("Bank list temporarily unavailable", 503)
    response.headers.update(PRIVATE)
    return {"banks": result}


class Resolve(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: UUID
    bank_code: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,32}$")
    account_number: str = Field(pattern=r"^[0-9]{10}$")


@router.post("/banks/resolve", dependencies=[Depends(limit)])
async def resolve(
    body: Resolve,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    enabled()
    check_csrf(request, db)
    recent(request)
    from redis.exceptions import RedisError

    from api.v1.app.cart.managers.cart_manager import response as cache

    try:
        catalog = json.loads(
            await cache.get("payluk:wallet-banks:" + credential_scope(settings)) or "[]"
        )
        matches = [bank for bank in catalog if bank["code"] == body.bank_code]
    except (RedisError, ValueError, TypeError, KeyError):
        reject("Reload the bank list before verifying your account", 409)
    if len(matches) != 1:
        reject("Reload and select a current bank before verifying your account", 409)
    bank_name = matches[0]["name"]
    customer = service.binding(db, service.owner(db, user.id), settings)
    fingerprint = service.private_digest(
        [body.bank_code, body.account_number, str(customer.id)], settings
    )
    row = db.scalar(
        select(WalletBank).where(
            WalletBank.buyer_id == user.id, WalletBank.client_id == body.client_id
        )
    )
    if row:
        if row.fingerprint != fingerprint or row.credential_scope != credential_scope(
            settings
        ):
            reject("This bank request changed", 409)
        if row.state not in {"resolved", "confirmed"} or row.expires_at <= utcnow():
            reject("Start a fresh bank-account check", 409)
        response.headers.update(PRIVATE)
        return bank_dto(row)
    # Persist only encrypted details, commit before external name enquiry.
    row = WalletBank(
        id=uuid4(),
        buyer_id=user.id,
        binding_id=customer.id,
        client_id=body.client_id,
        fingerprint=fingerprint,
        credential_scope=credential_scope(settings),
        state="resolving",
        ciphertext="",
        expires_at=utcnow() + timedelta(hours=24),
    )
    row.ciphertext = seal(
        canonical(
            {"bankCode": body.bank_code, "accountNumber": body.account_number}
        ).encode(),
        service.bank_aad(row),
        settings,
    )
    db.add(row)
    db.commit()
    customer_id, ident = customer.customer_id, row.id
    db.rollback()
    data = await provider_call(
        lambda api: api.resolve(customer_id, body.bank_code, body.account_number)
    )
    service.owner(db, user.id)
    row = db.get(WalletBank, ident, populate_existing=True)
    current = service.binding(db, db.get(service.User, user.id), settings)
    if (
        current.id != row.binding_id
        or not isinstance(data, dict)
        or data.get("accountNumber") != body.account_number
        or data.get("bankCode") != body.bank_code
        or not isinstance(data.get("accountName"), str)
        or not 1 <= len(data["accountName"]) <= 200
        or ("bankName" in data and data["bankName"] != bank_name)
    ):
        row.state = "review"
        db.commit()
        reject("Account details require another check", 409)
    value = {k: data[k] for k in ("accountName", "accountNumber", "bankCode")}
    value["bankName"] = bank_name
    row.ciphertext = seal(canonical(value).encode(), service.bank_aad(row), settings)
    row.state = "resolved"
    db.commit()
    response.headers.update(PRIVATE)
    return bank_dto(row)


class Acknowledge(BaseModel):
    model_config = ConfigDict(extra="forbid")
    acknowledged: StrictBool


@router.post("/banks/{bank_id}/confirm")
def confirm_bank(
    bank_id: UUID,
    body: Acknowledge,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    enabled()
    check_csrf(request, db)
    recent(request)
    customer = service.binding(db, service.owner(db, user.id), settings)
    row = db.get(WalletBank, bank_id)
    if not row or row.buyer_id != user.id:
        reject("Bank account unavailable", 404)
    latest = db.scalar(
        select(WalletBank.id)
        .where(WalletBank.buyer_id == user.id)
        .order_by(WalletBank.created_at.desc())
        .limit(1)
    )
    if (
        body.acknowledged is not True
        or row.state not in {"resolved", "confirmed"}
        or row.binding_id != customer.id
        or row.credential_scope != credential_scope(settings)
        or row.expires_at <= utcnow()
        or latest != row.id
    ):
        reject("Review the latest verified account name before confirming", 409)
    row.state, row.confirmed_at = "confirmed", row.confirmed_at or utcnow()
    db.commit()
    response.headers.update(PRIVATE)
    return bank_dto(row)


class Withdraw(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: UUID
    bank_id: UUID
    amount_minor: int = Field(strict=True, ge=100000, le=9007199254740991)


@router.post("/withdrawals", dependencies=[Depends(limit)])
def withdraw(
    body: Withdraw,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    enabled()
    check_csrf(request, db)
    recent(request)
    result = service.request_withdrawal(
        db,
        user.id,
        bank_id=body.bank_id,
        client_id=body.client_id,
        amount_minor=body.amount_minor,
        config=settings,
    )
    db.commit()
    response.headers.update(PRIVATE)
    return result


class Confirm(Acknowledge):
    client_id: UUID
    quote_version: str = Field(pattern=r"^[a-f0-9]{64}$")


@router.post("/withdrawals/{reference}/confirm", dependencies=[Depends(limit)])
def confirm_withdrawal(
    reference: str,
    body: Confirm,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    enabled()
    check_csrf(request, db)
    recent(request)
    result = service.confirm(
        db,
        user.id,
        reference,
        client_id=body.client_id,
        version=body.quote_version,
        acknowledged=body.acknowledged,
        config=settings,
    )
    db.commit()
    response.headers.update(PRIVATE)
    return result
