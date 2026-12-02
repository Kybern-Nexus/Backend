"""Isolated milestone contracts with synthetic HTTP; no provider calls or DB."""

import asyncio
import json
from dataclasses import FrozenInstanceError, replace
from decimal import Decimal
from uuid import UUID, uuid4

import httpx
import pytest

from api.infrastructure.payluk import PaylukConfig
from api.infrastructure.payluk_api import PaylukAPIUnavailable, StagingAPI
from api.infrastructure.payluk_basket_plan import build
from api.infrastructure.payluk_json import canonical
from api.infrastructure.payluk_milestone_contract import (
    CommittedWrite,
    MilestoneSpec,
    confirm_milestone,
    confirmation_digest,
    create_digest,
    create_milestone,
    read_milestones,
    validate_creation,
)

SELLER, BUYER, ESCROW = "a" * 24, "b" * 24, "c" * 24
TOKEN = "PY_synthetic_milestones"


def spec():
    plan = build(
        {
            "currency": "NGN",
            "fulfilment": {"method": "pickup"},
            "fulfilment_fee_minor": 0,
            "known_total_minor": 100000,
            "items": [
                {
                    "key": str(UUID(int=i)),
                    "product_name": "Synthetic product",
                    "variant_name": f"Option {i}",
                    "total_minor": amount,
                }
                for i, amount in [(1, 50050), (2, 49950)]
            ],
        }
    )
    return MilestoneSpec(plan, SELLER, "Two products from Synthetic Store", 7)


def escrow(command):
    return {
        "id": ESCROW,
        "paymentToken": TOKEN,
        "purpose": command.purpose,
        "sellerId": SELLER,
        "isSeller": True,
        "settlementType": "MILESTONE",
        "whoPays": "seller",
        "amount": Decimal("1000.00"),
        "additionalFee": 0,
        "fee": Decimal("15.00"),
        "totalQuantity": 1,
        "maxDelivery": 7,
        "deliveryTimeline": "days",
        "status": "PENDING",
        "state": "AWAITING_PAYMENT",
        "milestones": [
            {
                "id": ident * 24,
                "title": line.title,
                "amount": Decimal(line.amount_minor) / 100,
                "status": "PENDING",
                "releasedAt": None,
                "customerId": None,
            }
            for ident, line in zip(["d", "e"], command.plan.lines)
        ],
    }


def response(data):
    return httpx.Response(
        200, content=canonical({"status": 200, "data": data}).encode()
    )


def api(handler, mode="test"):
    return StagingAPI(
        PaylukConfig(f"sk_{mode}_synthetic", f"pk_{mode}_synthetic"),
        transport=httpx.MockTransport(handler),
    )


def fence(command):
    return CommittedWrite(uuid4(), create_digest(command))


@pytest.mark.parametrize("mode", ["test", "live"])
def test_one_exact_json_create_uses_seller_scope_and_configured_environment(mode):
    command, calls = spec(), []

    def handle(request):
        calls.append(request)
        assert request.method == "POST"
        assert request.url.path == "/v1/escrow/milestone/create"
        assert request.url.host == (
            "staging.api.payluk.ng" if mode == "test" else "api.payluk.ng"
        )
        assert request.headers["customer-id"] == SELLER
        assert request.headers["content-type"] == "application/json"
        body = json.loads(request.content, parse_float=Decimal)
        assert body["amount"] == 1000 and body["whoPays"] == "seller"
        assert [line["amount"] for line in body["milestones"]] == [
            Decimal("500.50"),
            Decimal("499.50"),
        ]
        assert all("customerId" not in line for line in body["milestones"])
        assert "additionalFee" not in body
        return response(escrow(command))

    async def run():
        client = api(handle, mode)
        try:
            result = await create_milestone(client, command, fence=fence(command))
            assert result.data["id"] == ESCROW
            assert "PY_synthetic" not in repr(result)
        finally:
            await client.close()

    asyncio.run(run())
    assert len(calls) == 1


def test_write_claim_is_required_and_cannot_be_reused_for_changed_command():
    command, calls = spec(), []

    async def run():
        client = api(lambda request: calls.append(request))
        try:
            with pytest.raises(TypeError):
                await create_milestone(client, command)
            with pytest.raises(ValueError):
                await create_milestone(
                    client,
                    replace(command, purpose="Changed purpose"),
                    fence=fence(command),
                )
            with pytest.raises(ValueError):
                await confirm_milestone(
                    client,
                    escrow_id=ESCROW,
                    milestone_id="d" * 24,
                    buyer_id=BUYER,
                    fence=fence(command),
                )
        finally:
            await client.close()

    asyncio.run(run())
    assert calls == []
    with pytest.raises(FrozenInstanceError):
        command.purpose = "Changed"


@pytest.mark.parametrize(
    "change",
    [
        "beneficiary",
        "duplicate",
        "amount",
        "title",
        "parent",
        "payer",
        "status",
        "delivery",
        "fraction",
    ],
)
def test_creation_rejects_unmatched_or_already_settled_provider_facts(change):
    command = spec()
    data = escrow(command)
    if change == "beneficiary":
        data["milestones"][0]["customerId"] = BUYER
    elif change == "duplicate":
        data["milestones"][1]["id"] = data["milestones"][0]["id"]
    elif change == "amount":
        data["milestones"][0]["amount"] = 501
    elif change == "title":
        data["milestones"][0]["title"] = "Unrelated public title"
    elif change == "parent":
        data["amount"] = 1001
    elif change == "payer":
        data["whoPays"] = "buyer"
    elif change == "status":
        data["milestones"][0]["status"] = "RELEASED"
    elif change == "delivery":
        data["additionalFee"] = 10
    else:
        data["milestones"][0]["amount"] = Decimal("500.501")
    with pytest.raises(ValueError):
        validate_creation(command, data)


def test_bounded_spec_rejects_scalar_floats_totals_and_single_line():
    command = spec()
    for plan in [
        replace(command.plan, merchandise_minor=100000.0),
        replace(command.plan, merchandise_minor=99999),
        replace(command.plan, total_minor=True),
        replace(command.plan, lines=command.plan.lines[:1]),
        replace(
            command.plan,
            lines=(
                replace(command.plan.lines[0], amount_minor=True),
                command.plan.lines[1],
            ),
        ),
    ]:
        with pytest.raises(ValueError):
            replace(command, plan=plan)
    with pytest.raises(ValueError):
        replace(command, max_delivery_days=True)


def test_read_preserves_bound_children_when_provider_order_changes_and_returns_frozen_values():
    command = spec()
    data = escrow(command)
    binding = validate_creation(command, data)
    with pytest.raises(TypeError):
        binding[command.plan.lines[0].line_key] = "f" * 24
    rows = list(reversed(data["milestones"]))
    rows[1] = {**rows[1], "status": "RELEASED", "releasedAt": "1796212800"}
    calls = []

    def handle(request):
        calls.append(request)
        assert (
            request.method == "GET"
            and request.url.path == "/v1/escrow/milestone/" + TOKEN
        )
        assert "customer-id" not in request.headers
        return response(rows)

    async def run():
        client = api(handle)
        try:
            records = await read_milestones(
                client, TOKEN, spec=command, binding=binding
            )
            assert records[0].milestone_id == "d" * 24
            assert records[0].amount_minor == 50050 and records[0].status == "RELEASED"
            with pytest.raises(FrozenInstanceError):
                records[0].status = "PENDING"
        finally:
            await client.close()

    asyncio.run(run())
    assert len(calls) == 1


@pytest.mark.parametrize(
    "change",
    [
        "id",
        "status",
        "amount",
        "beneficiary",
        "missing",
        "status_type",
        "released_missing",
        "released_timestamp",
    ],
)
def test_read_never_adopts_mutated_or_incomplete_original_binding(change):
    command = spec()
    original = escrow(command)
    binding = validate_creation(command, original)
    rows = original["milestones"]
    if change == "id":
        rows[0]["id"] = "f" * 24
    elif change == "status":
        rows[0]["status"] = "UNRECOGNIZED"
    elif change == "amount":
        rows[0]["amount"] = 501
    elif change == "beneficiary":
        rows[0]["customerId"] = BUYER
    elif change == "status_type":
        rows[0]["status"] = []
    elif change == "released_missing":
        rows[0]["status"] = "RELEASED"
    elif change == "released_timestamp":
        rows[0].update(status="RELEASED", releasedAt="invalid")
    else:
        rows.pop()

    async def run():
        client = api(lambda request: response(rows))
        try:
            with pytest.raises(ValueError):
                await read_milestones(client, TOKEN, spec=command, binding=binding)
        finally:
            await client.close()

    asyncio.run(run())


def test_confirm_posts_once_in_buyer_scope_and_ack_is_not_cash_evidence():
    calls = []

    def handle(request):
        calls.append(request)
        assert request.method == "POST"
        assert request.url.path == f"/v1/escrow/milestone/confirm/{ESCROW}/{'d' * 24}"
        assert request.headers["customer-id"] == BUYER and request.content == b""
        return response({"id": ESCROW, "status": "ONGOING", "state": "OPENED"})

    async def run():
        client = api(handle)
        try:
            claim = CommittedWrite(
                uuid4(), confirmation_digest(ESCROW, "d" * 24, BUYER)
            )
            result = await confirm_milestone(
                client,
                escrow_id=ESCROW,
                milestone_id="d" * 24,
                buyer_id=BUYER,
                fence=claim,
            )
            assert result.data["status"] == "ONGOING"
            assert "approval" not in result.data and "funds_released" not in result.data
        finally:
            await client.close()

    asyncio.run(run())
    assert len(calls) == 1


@pytest.mark.parametrize(
    "status,body",
    [
        (302, b""),
        (429, b"private provider details"),
        (500, b"private provider details"),
        (200, b'{"status":200,"data":[],"data":{}}'),
        (200, b'{"status":200,"data":{"amount":NaN}}'),
    ],
)
def test_transport_errors_redirects_and_ambiguous_json_do_not_retry_or_echo(
    status, body
):
    command, calls = spec(), []

    def handle(request):
        calls.append(request)
        return httpx.Response(
            status,
            content=body,
            headers={"Location": "https://external.example", "Retry-After": "90"},
        )

    async def run():
        client = api(handle)
        try:
            with pytest.raises(PaylukAPIUnavailable) as error:
                await create_milestone(client, command, fence=fence(command))
            assert "private provider" not in str(error.value)
        finally:
            await client.close()

    asyncio.run(run())
    assert len(calls) == 1


def test_read_requires_original_binding_before_transport():
    calls = []

    async def run():
        client = api(lambda request: calls.append(request))
        try:
            for binding in [None, {}]:
                with pytest.raises(ValueError):
                    await read_milestones(client, TOKEN, spec=spec(), binding=binding)
        finally:
            await client.close()

    asyncio.run(run())
    assert calls == []


def test_confirmation_rejects_a_wrong_parent_acknowledgment_without_repeating_post():
    calls = []

    def handle(request):
        calls.append(request)
        return response({"id": "f" * 24, "status": "ONGOING"})

    async def run():
        client = api(handle)
        try:
            claim = CommittedWrite(
                uuid4(), confirmation_digest(ESCROW, "d" * 24, BUYER)
            )
            with pytest.raises(ValueError):
                await confirm_milestone(
                    client,
                    escrow_id=ESCROW,
                    milestone_id="d" * 24,
                    buyer_id=BUYER,
                    fence=claim,
                )
        finally:
            await client.close()

    asyncio.run(run())
    assert len(calls) == 1


def test_identical_public_items_cannot_rebind_a_committed_claim_to_another_cart():
    original = spec()
    changed = replace(
        original,
        plan=replace(
            original.plan,
            lines=(
                replace(original.plan.lines[0], line_key=str(uuid4())),
                original.plan.lines[1],
            ),
        ),
    )
    assert original.plan.public_items() == changed.plan.public_items()
    assert create_digest(original) != create_digest(changed)

    class ForbiddenAPI:
        async def _request(self, *args, **kwargs):
            raise AssertionError("A re-bound claim must not reach the provider")

    with pytest.raises(ValueError, match="claim"):
        asyncio.run(
            create_milestone(
                ForbiddenAPI(),
                changed,
                fence=CommittedWrite(uuid4(), create_digest(original)),
            )
        )


@pytest.mark.parametrize("binding", [None, {}, {"unrelated-line": "a" * 24}])
def test_read_cannot_adopt_children_without_the_complete_original_binding(binding):
    class ForbiddenAPI:
        async def _request(self, *args, **kwargs):
            raise AssertionError("Unbound reads must not reach the provider")

    with pytest.raises(ValueError, match="original item binding"):
        asyncio.run(
            read_milestones(ForbiddenAPI(), TOKEN, spec=spec(), binding=binding)
        )
