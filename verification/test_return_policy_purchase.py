"""Real frozen checkout policy, verified handover clock and food/fault boundaries."""

# ruff: noqa: F401
from datetime import timedelta
from uuid import uuid4
import pytest
from fastapi import HTTPException
from api.modules.commerce import return_policy, disputes
from api.v1.app.user.models.user_model import User
from verification.test_receipt_confirmation import (
    received as received,
    funded,
    buyer_cart as buyer_cart,
    catalog,
    chat,
    identity,
    prepared,
    scenario,
    work,
)

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def enabled_policy(buyer_cart):
    ctx, _ = buyer_cart
    with ctx[0].begin() as db:
        return_policy.update(
            db,
            db.get(User, ctx[1]),
            return_policy.Update(
                client_id=uuid4(), expected_revision=0, change_of_mind_enabled=True
            ),
        )


@pytest.mark.parametrize(
    "food,perishable,opened,used,valid",
    [
        (False, False, False, False, True),
        (True, False, False, False, True),
        (True, True, False, False, False),
        (True, False, True, False, False),
        (False, False, False, True, False),
    ],
)
def test_purchase_food_condition_rules(received, food, perishable, opened, used, valid):
    body = disputes.OpenCase(
        client_id=uuid4(),
        reason="change_of_mind",
        detail="Synthetic policy-based return request",
        items=[{"item_id": received.item_id, "quantity": "0.25"}],
        return_declaration=disputes.ReturnDeclaration(
            food=food, perishable_food=perishable, opened=opened, used=used
        ),
    )
    with received.ctx[0].begin() as db:
        if valid:
            result = disputes.open_case(
                db,
                received.ctx[2],
                received.ident,
                body,
                now=received.handed_at + timedelta(seconds=1),
            )
            assert result["reason"] == "change_of_mind"
        else:
            with pytest.raises(HTTPException):
                disputes.open_case(
                    db,
                    received.ctx[2],
                    received.ident,
                    body,
                    now=received.handed_at + timedelta(seconds=1),
                )


def test_later_policy_edit_does_not_extend_purchase_return_window(received):
    with received.ctx[0].begin() as db:
        current = return_policy.snapshot(
            db,
            received.order["snapshot"]["store_id"]
            if "store_id" in received.order["snapshot"]
            else db.get(disputes.CheckoutOrder, received.ident).store_id,
        )
        return_policy.update(
            db,
            db.get(User, received.ctx[1]),
            return_policy.Update(
                client_id=uuid4(),
                expected_revision=current["revision"],
                change_of_mind_enabled=True,
                window_days=30,
            ),
        )
        body = disputes.OpenCase(
            client_id=uuid4(),
            reason="change_of_mind",
            detail="Request at original policy boundary",
            items=[{"item_id": received.item_id, "quantity": "0.25"}],
            return_declaration=disputes.ReturnDeclaration(
                food=False, perishable_food=False, opened=False, used=False
            ),
        )
        with pytest.raises(HTTPException):
            disputes.open_case(
                db,
                received.ctx[2],
                received.ident,
                body,
                now=received.handed_at + timedelta(days=7),
            )


def test_problematic_food_remains_protected_outside_change_of_mind_conditions(received):
    body = disputes.OpenCase(
        client_id=uuid4(),
        reason="damaged",
        detail="Synthetic damaged perishable goods",
        items=[{"item_id": received.item_id, "quantity": "0.25"}],
        return_declaration=disputes.ReturnDeclaration(
            food=True, perishable_food=True, opened=True, used=False
        ),
    )
    with received.ctx[0].begin() as db:
        result = disputes.open_case(
            db,
            received.ctx[2],
            received.ident,
            body,
            now=received.handed_at + timedelta(seconds=1),
        )
        assert result["reason"] == "damaged"
