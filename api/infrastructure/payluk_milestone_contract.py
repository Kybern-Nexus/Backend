"""Low-level milestone transport, not funding/release/refund authority.

Callers must commit a durable claim before constructing CommittedWrite; a digest
cannot prove that commit. Timeout/acknowledgment never authorizes money or retries.
"""

import hashlib
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from types import MappingProxyType
from uuid import UUID

from api.infrastructure.payluk_api import (
    MAX_MINOR,
    CanonicalRecord,
    identifier,
    major_units,
    minor_units,
    payment_token,
)
from api.infrastructure.payluk_basket_plan import (
    BasketLine,
    BasketPlan,
    bind_milestones,
)
from api.infrastructure.payluk_json import canonical


@dataclass(frozen=True, repr=False)
class MilestoneSpec:
    plan: BasketPlan
    seller_id: str
    purpose: str
    max_delivery_days: int

    def __post_init__(self):
        identifier(self.seller_id)
        plan = self.plan
        if (
            not isinstance(plan, BasketPlan)
            or not isinstance(plan.lines, tuple)
            or not 2 <= len(plan.lines) <= 100
        ):
            raise ValueError("A frozen multi-item manifest is required")
        seen = set()
        for ordinal, line in enumerate(plan.lines, 1):
            if (
                not isinstance(line, BasketLine)
                or type(line.ordinal) is not int
                or line.ordinal != ordinal
                or not isinstance(line.title, str)
                or not line.title.startswith(f"{ordinal}. ")
                or not 1 <= len(line.title) <= 120
                or not line.title.isprintable()
            ):
                raise ValueError("Unique public ordinal item titles are required")
            if (
                str(UUID(line.line_key)) != line.line_key
                or line.line_key in seen
                or type(line.amount_minor) is not int
                or not 100 <= line.amount_minor <= MAX_MINOR
            ):
                raise ValueError(
                    "Exact original item amounts and identities are required"
                )
            seen.add(line.line_key)
        if (
            plan.currency != "NGN"
            or type(plan.merchandise_minor) is not int
            or not 100000 <= plan.merchandise_minor <= MAX_MINOR
            or sum(line.amount_minor for line in plan.lines) != plan.merchandise_minor
        ):
            raise ValueError("Milestone amounts must conserve the NGN principal")
        if (
            type(plan.delivery_minor) is not int
            or not 0 <= plan.delivery_minor <= MAX_MINOR
            or type(plan.total_minor) is not int
            or plan.total_minor > MAX_MINOR
            or plan.total_minor != plan.merchandise_minor + plan.delivery_minor
        ):
            raise ValueError("The separate delivery charge must remain exact")
        if (
            not isinstance(self.purpose, str)
            or not 1 <= len(self.purpose) <= 120
            or not self.purpose.strip()
            or not self.purpose.isprintable()
            or type(self.max_delivery_days) is not int
            or not 1 <= self.max_delivery_days <= 365
        ):
            raise ValueError("Valid public purpose and delivery window are required")


@dataclass(frozen=True, repr=False)
class CommittedWrite:
    operation_id: UUID
    command_digest: str

    def __post_init__(self):
        if (
            not isinstance(self.operation_id, UUID)
            or not isinstance(self.command_digest, str)
            or not re.fullmatch(r"[a-f0-9]{64}", self.command_digest)
        ):
            raise ValueError("A caller-committed immutable write claim is required")


@dataclass(frozen=True, repr=False)
class MilestoneRecord:
    line_key: str
    milestone_id: str
    title: str
    amount_minor: int
    status: str
    released_at: str | None = field(default=None, repr=False)


def payload(spec):
    if not isinstance(spec, MilestoneSpec):
        raise ValueError("A validated milestone specification is required")
    return {
        "amount": Decimal(major_units(spec.plan.merchandise_minor)),
        "purpose": spec.purpose,
        "whoPays": "seller",
        "maxDelivery": spec.max_delivery_days,
        "deliveryTimeline": "days",
        "totalQuantity": 1,
        "milestones": [
            {"title": line.title, "amount": Decimal(major_units(line.amount_minor))}
            for line in spec.plan.lines
        ],
    }


def create_digest(spec):
    body = payload(spec)
    value = {
        "method": "POST",
        "path": "/v1/escrow/milestone/create",
        "seller_id": spec.seller_id,
        "payload": body,
        # These keys stay private; they bind identical public payloads to the
        # original cart rather than allowing the claim to be reassigned.
        "manifest": [
            {
                "line_key": line.line_key,
                "ordinal": line.ordinal,
                "amount_minor": line.amount_minor,
                "commission_basis_minor": line.commission_basis_minor,
                "delivery_minor": line.delivery_minor,
            }
            for line in spec.plan.lines
        ],
    }
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def confirmation_digest(escrow_id, milestone_id, buyer_id):
    value = {
        "method": "POST",
        "escrow_id": identifier(escrow_id),
        "milestone_id": identifier(milestone_id),
        "buyer_id": identifier(buyer_id),
    }
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def require_fence(fence, digest):
    if not isinstance(fence, CommittedWrite) or fence.command_digest != digest:
        raise ValueError("The committed write claim does not match this command")


def require_binding(spec, binding):
    if not isinstance(binding, Mapping) or set(binding) != {
        line.line_key for line in spec.plan.lines
    }:
        raise ValueError("The complete original item binding is required")
    ids = [identifier(value) for value in binding.values()]
    if len(set(ids)) != len(ids):
        raise ValueError("Original item references must be unique")


def validate_records(spec, records, *, binding=None, new=False):
    """Canonical children retain original identities; a token alone is not a line."""
    payload(spec)
    if not new:
        require_binding(spec, binding)
    if not isinstance(records, list) or not all(
        isinstance(row, dict) for row in records
    ):
        raise ValueError("Canonical milestone records required")
    held = []
    for row in records:
        status, released = row.get("status"), row.get("releasedAt")
        if not isinstance(status, str) or status not in {
            "PENDING",
            "RELEASED",
            "REFUNDED",
            "SPLIT",
        }:
            raise ValueError("Uncertain milestone state")
        if (new and status != "PENDING") or (
            status == "PENDING" and released is not None
        ):
            raise ValueError("Contradictory milestone state")
        if (released is not None or status == "RELEASED") and (
            not isinstance(released, str) or not re.fullmatch(r"[0-9]{1,12}", released)
        ):
            raise ValueError("Uncertain milestone timestamp")
        if "sellerId" in row and row["sellerId"] != spec.seller_id:
            raise ValueError("Changed milestone beneficiary")
        held.append({**row, "status": "PENDING", "releasedAt": None})
    current = bind_milestones(spec.plan, held, seller_id=spec.seller_id)
    if binding is not None and dict(binding) != current:
        raise ValueError("Original milestone identity changed")
    by_id = {row["id"]: row for row in records}
    return tuple(
        MilestoneRecord(
            line.line_key,
            current[line.line_key],
            line.title,
            line.amount_minor,
            by_id[current[line.line_key]]["status"],
            by_id[current[line.line_key]].get("releasedAt"),
        )
        for line in spec.plan.lines
    )


def validate_creation(spec, data):
    if not isinstance(data, dict):
        raise ValueError("Canonical milestone escrow required")
    identifier(data.get("id"))
    payment_token(data.get("paymentToken"))
    expected = {
        "settlementType": "MILESTONE",
        "whoPays": "seller",
        "isSeller": True,
        "purpose": spec.purpose,
        "maxDelivery": spec.max_delivery_days,
        "deliveryTimeline": "days",
        "status": "PENDING",
        "state": "AWAITING_PAYMENT",
    }
    if (
        any(data.get(key) != value for key, value in expected.items())
        or data.get("isSeller") is not True
        or type(data.get("maxDelivery")) is not int
        or data.get("sellerId", spec.seller_id) != spec.seller_id
        or minor_units(data.get("amount")) != spec.plan.merchandise_minor
    ):
        raise ValueError("Canonical parent escrow differs from the committed command")
    if "totalQuantity" in data and (
        type(data["totalQuantity"]) is not int or data["totalQuantity"] != 1
    ):
        raise ValueError("Parent quantity changed")
    if "additionalFee" in data and minor_units(data["additionalFee"]) != 0:
        raise ValueError("Creation cannot silently include a separate delivery fee")
    if "fee" in data:
        minor_units(data["fee"])  # Validate precision; never invent fee allocation.
    validate_records(spec, data.get("milestones"), new=True)
    return MappingProxyType(
        bind_milestones(spec.plan, data["milestones"], seller_id=spec.seller_id)
    )


async def create_milestone(api, spec, *, fence):
    """One JSON POST, only after the caller committed its exact write fence."""
    require_fence(fence, create_digest(spec))
    data = await api._request(
        "POST",
        "/v1/escrow/milestone/create",
        customer_id=spec.seller_id,
        content=canonical(payload(spec)).encode(),
        json_content=True,
    )
    validate_creation(spec, data)
    return CanonicalRecord(data)


async def read_milestones(api, token, *, spec, binding):
    payload(spec)
    require_binding(spec, binding)
    data = await api._request("GET", "/v1/escrow/milestone/" + payment_token(token))
    return validate_records(spec, data, binding=binding)


async def confirm_milestone(api, *, escrow_id, milestone_id, buyer_id, fence):
    """A single buyer-scoped POST acknowledgment, never cash/release evidence.

    Available documentation does not prove confirmation works while the parent
    is DISPUTED/INVESTIGATING. No retry or selective-refund behavior is inferred.
    """
    require_fence(fence, confirmation_digest(escrow_id, milestone_id, buyer_id))
    data = await api._request(
        "POST",
        f"/v1/escrow/milestone/confirm/{escrow_id}/{milestone_id}",
        customer_id=buyer_id,
    )
    expected = {
        "id": escrow_id,
        "escrowId": escrow_id,
        "milestoneId": milestone_id,
        "buyerId": buyer_id,
    }
    if not isinstance(data, dict) or any(
        data[k] != value for k, value in expected.items() if k in data
    ):
        raise ValueError("Unmatched milestone confirmation acknowledgment")
    return CanonicalRecord(data)
