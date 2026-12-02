"""Exact basket/child identity; no provider or database calls."""

import copy
from uuid import uuid4

import pytest

from api.infrastructure.payluk_basket_plan import bind_milestones, build


def basket():
    keys = [str(uuid4()), str(uuid4())]
    return {
        "currency": "NGN",
        "items": [
            {
                "key": keys[0],
                "product_name": "Shirt",
                "variant_name": "Blue / Medium",
                "total_minor": 600000,
                "agreed_total_minor": 650000,
            },
            {
                "key": keys[1],
                "product_name": "Shoes",
                "variant_name": "Black / 42",
                "total_minor": 400000,
            },
        ],
        "fulfilment": {"method": "delivery"},
        "fulfilment_fee_minor": 150000,
        "delivery_allocation": {
            "policy": "merchandise-proportional-largest-remainder-v1",
            "items": {keys[0]: 92857, keys[1]: 57143},
        },
        "known_total_minor": 1150000,
    }


def test_complete_order_preserves_discount_basis_and_one_delivery_charge():
    snapshot = basket()
    original = copy.deepcopy(snapshot)
    plan = build(snapshot)
    assert plan.merchandise_minor == 1000000 and plan.total_minor == 1150000
    assert sum(line.delivery_minor for line in plan.lines) == 150000
    assert plan.lines[0].commission_basis_minor == 650000
    assert plan.public_items() == [
        {"title": "1. Shirt · Blue / Medium", "amount_minor": 600000},
        {"title": "2. Shoes · Black / 42", "amount_minor": 400000},
    ]
    assert snapshot == original
    assert all(line.line_key not in repr(plan.public_items()) for line in plan.lines)
    assert "Shirt" not in repr(plan)


@pytest.mark.parametrize(
    "change",
    [
        lambda s: s.update(known_total_minor=1149999),
        lambda s: s["delivery_allocation"]["items"].update(
            {s["items"][0]["key"]: 89999}
        ),
        lambda s: s["items"][0].update(total_minor=True),
        lambda s: s["items"][0].update(total_minor=99),
        lambda s: s["items"][1].update(key=s["items"][0]["key"]),
        lambda s: s.update(store_credit={"amount_minor": 20000}),
        lambda s: s.update(currency="USD"),
    ],
)
def test_changed_or_unsupported_financial_scope_is_rejected(change):
    snapshot = basket()
    change(snapshot)
    with pytest.raises(ValueError):
        build(snapshot)


def records(plan):
    return [
        {
            "id": str(n) * 24,
            "title": line.title,
            "amount": f"{line.amount_minor // 100}.{line.amount_minor % 100:02d}",
            "status": "PENDING",
            "customerId": None,
            "releasedAt": None,
        }
        for n, line in enumerate(plan.lines, 1)
    ]


def test_matching_uses_original_title_amount_and_identity_instead_of_response_order():
    plan = build(basket())
    rows = records(plan)
    bound = bind_milestones(plan, list(reversed(rows)), seller_id="a" * 24)
    assert bound == {plan.lines[0].line_key: "1" * 24, plan.lines[1].line_key: "2" * 24}


@pytest.mark.parametrize(
    "change",
    [
        lambda r: r.pop(),
        lambda r: r[1].update(id=r[0]["id"]),
        lambda r: r[0].update(amount="6000.01"),
        lambda r: r[0].update(customerId="b" * 24),
        lambda r: r[0].update(title=r[1]["title"]),
        lambda r: r[0].update(status="RELEASED"),
    ],
)
def test_provider_cannot_reassign_or_release_a_new_item(change):
    plan = build(basket())
    rows = records(plan)
    change(rows)
    with pytest.raises(ValueError):
        bind_milestones(plan, rows, seller_id="a" * 24)


def test_pickup_and_duplicate_public_names_keep_distinct_original_lines():
    snapshot = basket()
    snapshot.update(
        fulfilment={"method": "pickup"},
        fulfilment_fee_minor=0,
        delivery_allocation=None,
        known_total_minor=1000000,
    )
    snapshot["items"][1].update(product_name="Shirt", variant_name="Blue / Medium")
    plan = build(snapshot)
    assert plan.delivery_minor == 0 and plan.total_minor == 1000000
    assert len({line.title for line in plan.lines}) == 2
    assert [line.ordinal for line in plan.lines] == [1, 2]


def test_balanced_but_reassigned_delivery_refund_shares_are_rejected():
    snapshot = basket()
    a, b = [line["key"] for line in snapshot["items"]]
    snapshot["delivery_allocation"]["items"][a] -= 1
    snapshot["delivery_allocation"]["items"][b] += 1
    with pytest.raises(ValueError, match="agreed-price policy"):
        build(snapshot)


def test_provider_minimum_cannot_be_disabled_by_configuration():
    with pytest.raises(ValueError, match="provider"):
        build(basket(), minimum_minor=0)


def test_parent_resolution_cannot_touch_an_unrelated_held_item():
    from api.infrastructure.payluk_basket_plan import require_complete_held_scope

    a, b = str(uuid4()), str(uuid4())
    binding = {a: "a" * 24, b: "b" * 24}
    with pytest.raises(ValueError, match="unrelated held"):
        require_complete_held_scope(
            binding, {"a" * 24: "PENDING", "b" * 24: "PENDING"}, frozenset([b])
        )
    require_complete_held_scope(
        binding, {"a" * 24: "RELEASED", "b" * 24: "PENDING"}, frozenset([b])
    )
    with pytest.raises(ValueError):
        require_complete_held_scope(
            binding, {"a" * 24: "RELEASED", "b" * 24: "PENDING"}, frozenset([a, b])
        )


@pytest.mark.parametrize(
    "states",
    [
        {"a" * 24: "PENDING"},
        {"a" * 24: "PENDING", "b" * 24: "UNKNOWN"},
        {"a" * 24: "REFUNDED", "b" * 24: "RELEASED"},
    ],
)
def test_incomplete_unknown_or_already_resolved_children_cannot_mint_scope(states):
    from api.infrastructure.payluk_basket_plan import require_complete_held_scope

    a, b = str(uuid4()), str(uuid4())
    with pytest.raises(ValueError):
        require_complete_held_scope({a: "a" * 24, b: "b" * 24}, states, frozenset([a]))


def test_odd_kobo_remains_exact_in_parent_and_child_binding():
    snapshot = basket()
    snapshot["items"][0]["total_minor"] += 1
    snapshot["known_total_minor"] += 1
    plan = build(snapshot)
    rows = records(plan)
    assert plan.total_minor == 1150001 and rows[0]["amount"] == "6000.01"
    assert (
        bind_milestones(plan, rows, seller_id="a" * 24)[plan.lines[0].line_key]
        == "1" * 24
    )
    rows[0]["amount"] = "6000.001"
    with pytest.raises(ValueError):
        bind_milestones(plan, rows, seller_id="a" * 24)
