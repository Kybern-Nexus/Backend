"""Only exact canonical observations start collection or authorize waybill access."""

# ruff: noqa: F401
import asyncio
from uuid import UUID, uuid4
from datetime import timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import select,func
from pydantic import SecretStr

from api.modules.commerce import refund_plans
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.shipment_models import FulfilmentEvent, LifecycleEvent
from api.modules.commerce.ledger_models import LedgerItem
from api.modules.shipping import booking, pickup, documents
from api.modules.shipping.models import ShippingBooking, ShippingBookingRead
from verification.test_courier_collection import (
    courier, paid_delivery, shipping, catalog, identity, work, buyer_cart, chat,
    command, read, post,
)

pytestmark=pytest.mark.integration


class CanonicalAPI:
    def __init__(self,factory,cfg):
        self.factory,self.cfg=factory,cfg
        self.statuses={}
        self.waybill=None
        self.wrong_address=False
        self.reads=0
    async def shipment(self,reference):
        self.reads+=1
        with self.factory() as db:
            row=db.scalar(select(ShippingBooking).where(ShippingBooking.provider_id==reference))
            saved=booking.payload(row,self.cfg)
        return {"provider_reference":reference,"courier_name":saved["courier_name"],"origin_address":"wrong" if self.wrong_address else saved["origin_address"],"destination_address":saved["destination_address"],"wallet_debit_minor":saved["wallet_debit_minor"],"currency":"NGN","status":self.statuses.get(reference,"pending"),"waybill_document":self.waybill}


def bookings(c):
    with c[0]() as db:
        return [(r.id,r.provider_id) for r in db.scalars(select(ShippingBooking).where(ShippingBooking.order_id==c[1]).order_by(ShippingBooking.created_at))]


def refresh(c,api,ident):
    from verification.test_shipping_preparation import reset
    reset((c[0],None,c[2]))
    return asyncio.run(booking.refresh_system(c[0],ident,c[2],adapter=api))


def test_canonical_pickup_starts_collection_once_without_receipt_or_release(courier):
    c=courier
    assert post(c,"ship",command(read(c))).status_code==200
    rows=bookings(c)
    api=CanonicalAPI(c[0],c[2]);api.statuses[rows[0][1]]="picked_up"
    assert refresh(c,api,rows[0][0])["refresh_outcome"]=="verified"
    value=read(c)
    assert value["tracking"]["state"]=="dispatched"
    assert value["tracking"]["collection_source"]=="carrier_reported"
    assert not value["tracking"]["handover_verified"]
    assert not value["funds_released"]
    assert refresh(c,api,rows[0][0])["refresh_outcome"]=="verified"
    with c[0]() as db:
        events=list(db.scalars(select(FulfilmentEvent).where(FulfilmentEvent.order_id==c[1],FulfilmentEvent.kind=="dispatched")))
        assert len(events)==1 and events[0].data["source"]=="carrier_verified"
        assert events[0].data["observation_id"]
        assert db.scalar(select(func.count()).select_from(LifecycleEvent).where(LifecycleEvent.order_id==c[1],LifecycleEvent.kind=="handover_verified"))==0
    assert c[3].creates==2


@pytest.mark.parametrize("status",["pending","confirmed","not-a-known-status"])
def test_booking_status_or_unrecognized_state_cannot_start_collection(courier,status):
    c=courier
    assert post(c,"ship",command(read(c))).status_code==200
    row=bookings(c)[0];api=CanonicalAPI(c[0],c[2]);api.statuses[row[1]]=status
    assert refresh(c,api,row[0])["refresh_outcome"]=="verified"
    assert read(c)["tracking"]["state"]=="packed"


def test_mismatched_pickup_evidence_never_advances_the_order(courier):
    c=courier
    assert post(c,"ship",command(read(c))).status_code==200
    row=bookings(c)[0];api=CanonicalAPI(c[0],c[2]);api.statuses[row[1]]="completed";api.wrong_address=True
    assert refresh(c,api,row[0])["refresh_outcome"]=="review"
    assert read(c)["tracking"]["state"]=="packed"
    assert not read(c)["funds_released"]


def cancellation(c):
    from api.modules.commerce import cancellations
    with c[0].begin() as db:
        order=db.get(CheckoutOrder,c[1]);item=db.scalar(select(LedgerItem).where(LedgerItem.order_id==order.id))
        result=cancellations.request(db,order.buyer_id,order.id,cancellations.Request(client_id=uuid4(),mode="cancel_now",reason="Buyer cancels before collection",items=[{"item_id":item.id,"quantity":"0.5"}]))
        return result


def test_refund_waits_for_all_label_cancellations_and_cancelled_labels_cannot_be_collected(courier):
    c=courier
    assert post(c,"ship",command(read(c))).status_code==200
    result=cancellation(c)
    def scope():
        with c[0]() as db:
            return refund_plans.scope(db,db.get(CheckoutOrder,c[1]),"cancellation",UUID(result["id"]))
    assert "courier_cancellation_pending" in scope()["blockers"]
    assert scope()["eligible"] is False
    api=CanonicalAPI(c[0],c[2])
    rows=bookings(c)
    for ident,ref in rows:
        api.statuses[ref]="cancelled";refresh(c,api,ident)
    assert "courier_cancellation_pending" not in scope()["blockers"]
    with c[0]() as db:
        order=db.get(CheckoutOrder,c[1]);assert pickup.cancellation_pending(db,order,c[2]) is False
    assert post(c,"dispatch",{**command(read(c)),"handed_to_carrier":True}).status_code==409


def test_earlier_collection_still_blocks_pre_dispatch_refund_after_later_cancellation(courier):
    c=courier
    assert post(c,"ship",command(read(c))).status_code==200
    # Start a cancellation first: physical collection must go to reconciliation,
    # not silently override the buyer request or turn a later cancel into no pickup.
    cancellation(c)
    api=CanonicalAPI(c[0],c[2]);rows=bookings(c)
    api.statuses[rows[0][1]]="picked_up";refresh(c,api,rows[0][0])
    for ident,ref in rows:
        api.statuses[ref]="cancelled";refresh(c,api,ident)
    with c[0]() as db:
        assert pickup.cancellation_pending(db,db.get(CheckoutOrder,c[1]),c[2]) is True


def test_waybill_is_private_owned_and_navigation_only(courier,monkeypatch):
    from api.modules.shipping import http
    c=courier
    monkeypatch.setattr(http,"settings",c[2]);c[4].app.include_router(http.router,prefix="/api/v1/commerce/shipping")
    assert post(c,"ship",command(read(c))).status_code==200
    row=bookings(c)[0];api=CanonicalAPI(c[0],c[2]);api.waybill="https://storage.googleapis.com/provider-waybills/sample.pdf"
    refresh(c,api,row[0])
    value=read(c);parcel=value["tracking"]["courier_booking"]["parcels"][0]
    assert parcel["contents"] and parcel["contents"][0]["name"]
    path=parcel["waybill_path"]
    assert path.endswith('/waybill') and not path.startswith('https:')
    response=c[4].get(path,follow_redirects=False)
    assert response.status_code==303
    assert response.headers['location']==api.waybill
    assert 'no-store' in response.headers['cache-control']
    assert response.headers['referrer-policy']=='no-referrer'
    c[5][0]='buyer'
    assert c[4].get(path,follow_redirects=False).status_code in {403,404}
    c[5][0]='merchant'
    rotated=c[2].model_copy(update={"SHIPPING_ACTIVE_KEY_ID":"v2","SHIPPING_ENCRYPTION_KEYS":SecretStr('{"v2":"MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA="}')})
    monkeypatch.setattr(http,"settings",rotated)
    unavailable=c[4].get(path,follow_redirects=False)
    assert unavailable.status_code==404 and 'location' not in unavailable.headers


def test_unapproved_document_host_is_not_exposed(courier):
    c=courier
    assert post(c,"ship",command(read(c))).status_code==200
    row=bookings(c)[0];api=CanonicalAPI(c[0],c[2]);api.waybill='https://unapproved.example/private.pdf'
    refresh(c,api,row[0])
    assert read(c)["tracking"]["courier_booking"]["parcels"][0]['waybill_path'] is None


@pytest.mark.parametrize('url',['http://storage.googleapis.com/a.pdf','https://storage.googleapis.com.evil.example/a.pdf','https://user:password@storage.googleapis.com/a.pdf','https://storage.googleapis.com:444/a.pdf','https://storage.googleapis.com/a.pdf#fragment','https://storage.googleapis.com/a.pdf\nInjected','javascript:alert(1)','https://storage.googleapis.com\\@evil.example/a.pdf'])
def test_document_url_cannot_escape_exact_https_host_policy(url):
    assert documents.safe_url(url,SimpleNamespace(SHIPPING_DOCUMENT_ALLOWED_HOSTS=['storage.googleapis.com'])) is None


def test_document_cdn_is_configurable_without_changing_logic():
    cfg=SimpleNamespace(SHIPPING_DOCUMENT_ALLOWED_HOSTS=['documents.courier.example'])
    url='https://documents.courier.example/label.pdf?token=synthetic'
    assert documents.safe_url(url,cfg)==url
