"""Buyer-only encrypted name resolution and explicit beneficiary confirmation."""

import asyncio
import json
import re
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Protocol
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from api.infrastructure.jobs.models import utcnow
from api.modules.conversations.crypto import open_text, seal

from . import ledger, shipments
from .after_sales_models import RefundBank
from .order_models import CheckoutOrder
from .service import reject

ADAPTERS = {}


class Resolve(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    client_id: UUID
    bank_code: str = Field(pattern=r"^[a-zA-Z0-9_-]{2,20}$")
    account_number: str = Field(pattern=r"^[0-9]{10}$")


class Confirm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resolution_id: UUID
    acknowledged: bool = Field(strict=True)


@dataclass(frozen=True)
class Resolution:
    provider: str
    bank_code: str
    account_number: str = field(repr=False)
    account_name: str = field(repr=False)
    beneficiary_token: str = field(repr=False)
    evidence_reference: str = field(repr=False)


class BankAdapter(Protocol):
    provider: str

    async def banks(self) -> list[dict[str, str]]: ...
    async def resolve(
        self, bank_code: str, account_number: str, reference: str
    ) -> Resolution: ...


def binding(row):
    return f"v1:refund-bank:{row.order_id}:{row.buyer_id}:{row.id}:{row.provider}"


def secret(row):
    return json.loads(open_text(row.ciphertext, binding(row)))


def save(row, value):
    row.ciphertext = seal(json.dumps(value, separators=(",", ":")), binding(row))


def owned(db, buyer, order_id, *, lock=False):
    q = select(CheckoutOrder).where(
        CheckoutOrder.id == order_id, CheckoutOrder.buyer_id == buyer
    )
    if lock:
        q = q.with_for_update().execution_options(populate_existing=True)
    order = db.scalar(q)
    if not order:
        reject("Refund bank details unavailable", 404)
    return order


def provider(db, order):
    scope = shipments.paid_scope(db, order)
    if not scope:
        reject("Resolve payment recovery before adding a refund account")
    return scope[0].provider


def dto(row, *, now=None):
    value = secret(row)
    expired = (now or utcnow()) >= row.expires_at
    return {
        "id": str(row.id),
        "state": row.state,
        "expired": expired,
        "bank_code": value["bank_code"],
        "account_last_four": value["account_number"][-4:],
        "account_name": value.get("account_name"),
        "expires_at": row.expires_at,
        "confirmed_at": row.confirmed_at,
    }


def latest(db, order_id, buyer):
    return db.scalar(
        select(RefundBank)
        .where(RefundBank.order_id == order_id, RefundBank.buyer_id == buyer)
        .order_by(RefundBank.sequence.desc())
        .limit(1)
    )


async def directory(factory, buyer, order_id):
    with factory() as db:
        order = owned(db, buyer, order_id)
        profile = provider(db, order)
    adapter = ADAPTERS.get(profile)
    if adapter is None:
        reject("Refund bank verification is awaiting financial-partner activation", 503)
    try:
        rows = await asyncio.wait_for(adapter.banks(), timeout=10)
    except Exception:
        reject("Bank directory is temporarily unavailable", 503)
    if (
        not isinstance(rows, list)
        or not 1 <= len(rows) <= 500
        or any(
            not isinstance(r, dict)
            or set(r) != {"code", "name"}
            or not re.fullmatch(r"[a-zA-Z0-9_-]{2,20}", r["code"])
            or not isinstance(r["name"], str)
            or not 1 <= len(r["name"]) <= 100
            for r in rows
        )
    ):
        reject("Bank directory is temporarily unavailable", 503)
    return rows


async def resolve(factory, buyer, order_id, body, *, now=None):
    now = now or utcnow()
    with factory.begin() as db:
        order = owned(db, buyer, order_id, lock=True)
        profile = provider(db, order)
        adapter = ADAPTERS.get(profile)
        if not adapter or adapter.provider != profile:
            reject(
                "Refund bank verification is awaiting financial-partner activation", 503
            )
        hashed = ledger.digest([str(order.id), str(body.client_id), profile])
        row = db.scalar(
            select(RefundBank).where(
                RefundBank.order_id == order.id, RefundBank.client_id == body.client_id
            )
        )
        if row:
            original = secret(row)
            if (
                row.buyer_id != buyer
                or row.fingerprint != hashed
                or original["bank_code"] != body.bank_code
                or original["account_number"] != body.account_number
            ):
                reject("This refund bank request changed")
            if row.state in {"resolved", "confirmed"}:
                return dto(row, now=now)
            if now >= row.expires_at:
                reject("This bank resolution expired. Start a fresh check.")
        else:
            from sqlalchemy import func

            count = db.scalar(
                select(func.count())
                .select_from(RefundBank)
                .where(
                    RefundBank.order_id == order.id,
                    RefundBank.created_at > now - timedelta(hours=1),
                )
            )
            if count >= 10:
                reject("Too many refund bank checks. Try again later.", 429)
            row = RefundBank(
                id=uuid4(),
                order_id=order.id,
                buyer_id=buyer,
                client_id=body.client_id,
                fingerprint=hashed,
                provider=profile,
                sequence=int(
                    db.scalar(
                        select(func.coalesce(func.max(RefundBank.sequence), 0)).where(
                            RefundBank.order_id == order.id
                        )
                    )
                )
                + 1,
                state="resolving",
                created_at=now,
                expires_at=now + timedelta(minutes=10),
            )
            save(
                row,
                {"bank_code": body.bank_code, "account_number": body.account_number},
            )
            db.add(row)
            db.flush()
        if row.resolution_attempts >= 3:
            reject(
                "This bank check has reached its retry limit. Start a new check later.",
                429,
            )
        row.resolution_attempts += 1
        db.flush()
        ident = row.id
    # Read-only resolution may be retried; no I/O while a DB lock is held.
    try:
        result = await asyncio.wait_for(
            adapter.resolve(body.bank_code, body.account_number, str(ident)), timeout=10
        )
        if (
            not isinstance(result, Resolution)
            or result.provider != profile
            or result.bank_code != body.bank_code
            or result.account_number != body.account_number
            or not 2 <= len(result.account_name.strip()) <= 200
            or not 1 <= len(result.beneficiary_token) <= 300
            or not 1 <= len(result.evidence_reference) <= 200
        ):
            raise ValueError()
    except Exception:
        reject(
            "Account-name resolution is temporarily unavailable. Retry the same check safely.",
            503,
        )
    with factory.begin() as db:
        owned(db, buyer, order_id, lock=True)
        row = db.get(RefundBank, ident, populate_existing=True)
        if row.state in {"resolved", "confirmed"}:
            return dto(row)
        if utcnow() >= row.expires_at:
            reject("Bank-name resolution expired. Start a fresh check.")
        save(
            row,
            {
                "bank_code": body.bank_code,
                "account_number": body.account_number,
                "account_name": result.account_name.strip(),
                "beneficiary_token": result.beneficiary_token,
                "evidence_digest": ledger.digest(result.evidence_reference),
            },
        )
        row.state = "resolved"
        db.flush()
        return dto(row)


def confirm(db, buyer, order_id, body, *, now=None):
    now = now or utcnow()
    owned(db, buyer, order_id, lock=True)
    row = db.get(RefundBank, body.resolution_id, populate_existing=True)
    if not row or row.order_id != order_id or row.buyer_id != buyer:
        reject("Refund bank details unavailable", 404)
    if not body.acknowledged:
        reject("Review and confirm the resolved bank account name")
    if row.state == "confirmed":
        return dto(row, now=now)
    if row.state != "resolved" or now >= row.expires_at:
        reject("Resolve the bank account name again before confirmation")
    if latest(db, order_id, buyer).id != row.id:
        reject("A newer refund bank check requires review")
    row.state = "confirmed"
    row.confirmed_at = now
    db.flush()
    return dto(row, now=now)
