"""Booking never fabricates collection; delivery codes cannot route to a seller."""

# ruff: noqa: F401
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, func

from api.infrastructure.identity.http import current_user
from api.modules.commerce import shipment_http, shipments
from api.modules.commerce.ledger_models import LedgerItem
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.receipt_models import ReceiptConfirmation
from api.modules.commerce.shipment_models import FulfilmentEvent, LifecycleEvent
from api.modules.shipping import collection, service
from api.v1.app.user.models.user_model import User
from api.v1.database.db import get_db
from verification.test_shipping_packing import (
    paid_delivery, ParcelAPI, shipping, catalog, identity, work, buyer_cart, chat,
)

pytestmark = pytest.mark.integration


@pytest.fixture
def courier(paid_delivery, monkeypatch):
    from api.v1.utils import config

    factory, merchant, cfg, oid, _, _ = paid_delivery
    api = ParcelAPI()
    monkeypatch.setattr(config, "settings", cfg)
    monkeypatch.setattr(shipment_http, "SessionLocal", factory)
    monkeypatch.setattr(shipment_http, "check_csrf", lambda *_: None)
    monkeypatch.setattr(service, "adapter_for", lambda _: api)
    with factory() as db:
        order = db.get(CheckoutOrder, oid)
        users = {role: db.get(User, ident) for role, ident in [("merchant", merchant), ("buyer", order.buyer_id)]}
    who = ["merchant"]
    app = FastAPI()
    app.include_router(shipment_http.router)
    app.dependency_overrides[current_user] = lambda: users[who[0]]
    def database():
        with factory() as db:
            yield db
    app.dependency_overrides[get_db] = database
    with TestClient(app) as client:
        yield factory, oid, cfg, api, client, who


def read(c):
    return c[4].get(f"/api/v1/commerce/fulfilments/merchant/{c[1]}").json()


def command(value):
    return {"client_id":str(uuid4()), "expected_revision":value["tracking"]["revision"], "expected_scope_version":value["tracking"]["scope_version"]}


def post(c, action, body):
    return c[4].post(f"/api/v1/commerce/fulfilments/merchant/{c[1]}/{action}", json=body)


def test_booking_and_replay_do_not_record_physical_collection(courier):
    c = courier
    before = read(c)
    assert before["tracking"]["courier_booking"]["state"] == "not_booked"
    payload = command(before)
    result = post(c, "ship", payload)
    assert result.status_code == 200, result.text
    value = result.json()
    assert value["tracking"]["state"] == "packed"
    assert value["tracking"]["revision"] == before["tracking"]["revision"]
    assert value["tracking"]["courier_booking"]["state"] == "booked"
    assert value["tracking"]["courier_booking"]["booked_parcels"] == 2
    assert value["tracking"]["handover_verified"] is False
    assert value["funds_released"] is False
    assert post(c, "ship", payload).status_code == 200
    assert c[3].creates == 2
    with c[0]() as db:
        assert db.scalar(select(func.count()).select_from(FulfilmentEvent).where(FulfilmentEvent.order_id==c[1], FulfilmentEvent.kind=="dispatched")) == 0


def test_collection_needs_complete_bookings_and_uses_server_courier_details(courier):
    c = courier
    before = read(c)
    denied = post(c, "dispatch", {**command(before), "handed_to_carrier":True})
    assert denied.status_code == 409
    assert read(c)["tracking"]["state"] == "packed"
    assert post(c, "ship", command(before)).status_code == 200
    body = {**command(read(c)), "handed_to_carrier":True, "carrier":"FORGED COURIER", "tracking_reference":"FORGED TRACKING"}
    result = post(c, "dispatch", body)
    assert result.status_code == 200, result.text
    assert result.json()["tracking"]["state"] == "dispatched"
    assert result.json()["tracking"]["handover_verified"] is False
    assert result.json()["funds_released"] is False
    assert post(c, "dispatch", body).status_code == 200
    with c[0]() as db:
        events = list(db.scalars(select(FulfilmentEvent).where(FulfilmentEvent.order_id==c[1],FulfilmentEvent.kind=="dispatched")))
        assert len(events) == 1
        assert events[0].data["carrier"] != "FORGED COURIER"
        assert events[0].data["tracking_reference"] != "FORGED TRACKING"
        assert db.scalar(select(func.count()).select_from(ReceiptConfirmation).where(ReceiptConfirmation.order_id==c[1])) == 0


def test_failed_uncertain_booking_cannot_be_collected_or_rebooked(courier):
    c = courier
    c[3].fail_booking = True
    value = read(c)
    assert post(c, "ship", command(value)).status_code != 200
    state = read(c)
    assert state["tracking"]["courier_booking"]["state"] == "review"
    assert state["tracking"]["courier_booking"]["can_record_collection"] is False
    assert post(c, "dispatch", {**command(state), "handed_to_carrier":True}).status_code == 409
    assert post(c, "ship", command(state)).status_code != 200
    assert c[3].creates == 1


def test_delivery_code_and_seller_verification_are_not_available(courier):
    c = courier
    value = read(c)
    c[5][0] = "buyer"
    result = c[4].post(f"/api/v1/commerce/fulfilments/buyer/{c[1]}/code", json={"client_id":str(uuid4()),"expected_revision":value["tracking"]["lifecycle_revision"],"expected_scope_version":value["tracking"]["scope_version"]})
    assert result.status_code == 409
    c[5][0] = "merchant"
    response = post(c, "handover", {"client_id":str(uuid4()),"expected_revision":value["tracking"]["lifecycle_revision"],"expected_scope_version":value["tracking"]["scope_version"],"code":"12345678"})
    assert response.status_code == 409
    assert "handover" not in read(c)["tracking"]["actions"]
    assert "code" not in read(c)["tracking"]["buyer_actions"]
    with c[0]() as db:
        assert db.scalar(select(func.count()).select_from(LifecycleEvent).where(LifecycleEvent.order_id==c[1],LifecycleEvent.kind.in_(["code_issued","handover_verified"]))) == 0


def test_rotated_provider_scope_cannot_authorize_collection(courier):
    from pydantic import SecretStr
    from api.modules.commerce.fulfilment_scope import plan

    c = courier
    assert post(c, "ship", command(read(c))).status_code == 200
    other = c[2].model_copy(update={"SHIPBUBBLE_API_KEY":SecretStr("sb_sandbox_other_collection")})
    with c[0]() as db:
        order = db.get(CheckoutOrder,c[1])
        result = collection.project(db,order,plan(db,order),other)
        assert result["state"] == "review"
        assert not result["can_record_collection"]
        assert result["parcels"] == []


def test_collection_requires_explicit_consent_and_merchant_ownership(courier):
    c = courier
    assert post(c, "ship", command(read(c))).status_code == 200
    value = read(c)
    assert post(c, "dispatch", {**command(value), "handed_to_carrier":False}).status_code == 422
    c[5][0] = "buyer"
    assert post(c, "ship", command(value)).status_code == 403
    assert post(c, "dispatch", {**command(value), "handed_to_carrier":True}).status_code == 403
    c[5][0] = "merchant"
    assert read(c)["tracking"]["state"] == "packed"
    assert c[3].creates == 2


def test_changed_paid_quantities_cannot_use_old_parcels_as_collection_evidence(courier):
    from verification.test_shipping_packing import cancel_and_repack

    c = courier
    assert post(c, "ship", command(read(c))).status_code == 200
    # The ordinary buyer cancellation changes the required physical parcel set.
    with c[0]() as db:
        order = db.get(CheckoutOrder,c[1])
        item = db.scalar(select(LedgerItem).where(LedgerItem.order_id==order.id))
    cancel_and_repack((c[0], c[4].app.dependency_overrides[current_user]().id, c[2], c[1]), "0.5")
    value = read(c)
    assert value["tracking"]["courier_booking"]["state"] == "review"
    assert post(c, "dispatch", {**command(value), "handed_to_carrier":True}).status_code == 409
    assert read(c)["tracking"]["state"] == "packed"
    assert c[3].creates == 2
