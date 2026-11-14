"""Negative financial identity/amount tests; no network or payment authority."""
import asyncio
from dataclasses import replace
from datetime import datetime, timezone, timedelta
from decimal import Decimal

import pytest
from api.infrastructure.payluk_api import CanonicalRecord
from api.infrastructure.payluk_capture import ExpectedCapture, CaptureNeedsReview, validate_capture, collect_capture

NOW = datetime(2026, 11, 14, 12, tzinfo=timezone.utc)


def fixture():
    expected = ExpectedCapture("a"*24,"PY_synthetic","b"*24,"c"*24,"mp-"+"d"*32,100000,20000,1500,NOW-timedelta(minutes=2),42)
    escrow = dict(id=expected.escrow_id,paymentToken=expected.token,isSeller=True,whoPays="seller",
        settlementType="STANDARD",totalQuantity=1,status="ONGOING",state="OPENED",amount=1000,
        additionalFee=200,fee=15,paidAt=str(int((NOW-timedelta(minutes=1)).timestamp())))
    transaction = dict(id="e"*24,reference=expected.reference,transactionType="escrow",status="success",
        creditType="debit",currency="NGN",amount=1200,fee=0,escrowDetails=dict(paymentToken=expected.token))
    return expected,escrow,transaction


def test_scoped_reads_bind_buyer_seller_reference_token_charge_amount_and_time():
    expected,escrow,transaction=fixture()
    class API:
        calls=[]
        async def escrow(self,token,*,customer_id):
            self.calls.append(("escrow",token,customer_id));return CanonicalRecord(escrow)
        async def transaction(self,reference,*,customer_id):
            self.calls.append(("transaction",reference,customer_id));return CanonicalRecord(transaction)
    api=API();evidence=asyncio.run(collect_capture(api,expected,now=NOW))
    assert api.calls == [("escrow",expected.token,expected.seller_id),("transaction",expected.reference,expected.buyer_id)]
    assert evidence.amount_minor == 120000 and evidence.charge_id == transaction["id"]
    assert evidence.funded_at == NOW-timedelta(minutes=1)
    assert expected.reference not in repr(evidence) and expected.token not in repr(expected)


@pytest.mark.parametrize("side,key,value",[
    ("escrow","id","f"*24),("escrow","paymentToken","PY_other"),("escrow","isSeller",False),
    ("escrow","whoPays","buyer"),("escrow","settlementType","MILESTONE"),("escrow","totalQuantity",True),
    ("escrow","totalQuantity",2),("escrow","amount",999),("escrow","additionalFee",201),("escrow","fee",0),
    ("escrow","amount",1000.0),("escrow","amount",Decimal("1000.00001")),
    ("escrow","status","PENDING"),("escrow","status","REFUNDED"),("escrow","status","SPLIT"),
    ("escrow","state","CLOSED"),("escrow","paidAt",None),("escrow","paidAt",123),
    ("escrow","paidAt","999999999999"),("escrow","paidAt","1"),
    ("escrow","sellerId","f"*24),("escrow","buyerId","f"*24),("escrow","environment","live"),("escrow","merchantId",43),
    ("transaction","reference","mp-"+"f"*32),("transaction","transactionType","transfer"),
    ("transaction","status","reversed"),("transaction","creditType","credit"),("transaction","currency","USD"),
    ("transaction","amount",1000),("transaction","fee",1),("transaction","customerId","f"*24),
    ("transaction","id",None),("transaction","escrowDetails",{}),("transaction","environment","live"),("transaction","merchantId",True),
])
def test_wrong_order_party_amount_direction_status_or_time_is_never_payment_evidence(side,key,value):
    expected,escrow,transaction=fixture()
    (escrow if side=="escrow" else transaction)[key]=value
    with pytest.raises(CaptureNeedsReview):validate_capture(expected,escrow,transaction,now=NOW)


def test_another_escrow_token_in_transaction_cannot_fund_same_amount_order():
    expected,escrow,transaction=fixture();transaction["escrowDetails"]["paymentToken"]="PY_other"
    with pytest.raises(CaptureNeedsReview):validate_capture(expected,escrow,transaction,now=NOW)


def test_late_success_remains_evidence_for_recovery_instead_of_ignoring_captured_funds():
    expected,escrow,transaction=fixture()
    assert validate_capture(expected,escrow,transaction,now=NOW+timedelta(days=2)).amount_minor==120000


@pytest.mark.parametrize("changes",[{"buyer_id":"c"*24},{"reference":"browser-reference"},{"merchandise_minor":True},{"delivery_minor":-1},{"created_at":NOW.replace(tzinfo=None)}])
def test_untrusted_binding_is_rejected(changes):
    expected,_,_=fixture()
    with pytest.raises(ValueError):replace(expected,**changes)


def test_second_precision_provider_time_accepts_same_second_as_local_attempt_creation():
    expected,escrow,transaction=fixture()
    expected=replace(expected,created_at=NOW.replace(microsecond=900000))
    escrow["paidAt"]=str(int(NOW.timestamp()))
    assert validate_capture(expected,escrow,transaction,now=NOW+timedelta(seconds=1)).funded_at==NOW
