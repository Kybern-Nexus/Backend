"""PostgreSQL-owned escrow provenance; no provider or financial execution."""
# ruff: noqa: F401
import base64
import copy
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import importlib
import json
from uuid import uuid4

import pytest
from pydantic import SecretStr
from sqlalchemy import select, delete, func
from sqlalchemy.exc import DBAPIError
from fastapi import HTTPException

from verification.test_payment_stock_coordination import scenario, prepared, buyer_cart, chat, catalog, identity, work, quote, begin
from api.infrastructure.jobs.models import utcnow
from api.infrastructure.payluk_api import CanonicalRecord
from api.infrastructure.payluk_capture import CaptureNeedsReview
from api.infrastructure.payluk_crypto import open_payload
from api.infrastructure.payluk_models import PaylukCustomerBinding
from api.infrastructure.payluk_order_models import PaylukOrderBinding
from api.infrastructure.payluk_order_bindings import bind_attempt, load_expected, aad, escrow_purpose
from api.infrastructure.payluk_persistence import profile_digest, user_profile
from api.modules.commerce.payment_models import PaymentAttempt
from api.modules.commerce.order_models import CheckoutOrder
from api.v1.app.user.models.user_model import User
from api.v1.utils.config import settings

pytestmark=pytest.mark.integration


@pytest.fixture
def case(scenario):
    ctx,order=scenario
    cfg=settings.model_copy(update={"PAYLUK_MERCHANT_ID":42,
        "PAYLUK_SECRET_KEY":SecretStr("sk_test_synthetic"),"PAYLUK_PUBLIC_KEY":SecretStr("pk_test_synthetic"),
        "PAYLUK_STAGING_RECONCILIATION_ENABLED":True,"PAYLUK_PROFILE_BINDING_KEY":SecretStr("synthetic-binding-profile-key-for-test"),
        "PAYLUK_ENCRYPTION_KEYS":SecretStr(json.dumps({"v1":base64.b64encode(b'1'*32).decode()}))})
    ids=[]
    with ctx[0].begin() as db:
        for i,uid in enumerate([ctx[2],ctx[1]]):
            user=db.get(User,uid);user.first_name='Synthetic';user.last_name='Buyer' if i==0 else 'Seller';user.phone=f'0800000000{i+1}';user.email_verified=True
            row=PaylukCustomerBinding(id=uuid4(),environment='test',merchant_id=42,user_id=uid,
                profile_digest=profile_digest(user_profile(user),uid,cfg),encrypted_profile='synthetic-existing-encrypted-profile',
                consent_version='synthetic-v1',consent_at=utcnow(),customer_id=('b' if i==0 else 'c')*24,state='verified',verified_at=utcnow())
            db.add(row);ids.append(row.id)
    attempt=begin(ctx,order,quote(order).model_copy(update={'provider':'payluk'}))
    try:
        with ctx[0]() as db:
            a=db.get(PaymentAttempt,attempt);o=db.get(CheckoutOrder,a.order_id);line=o.snapshot['items'][0]
            data=dict(id='a'*24,paymentToken='PY_synthetic',purpose=escrow_purpose(o),
                isSeller=True,whoPays='seller',settlementType='STANDARD',totalQuantity=1,maxDelivery=7,deliveryTimeline='days',state='AWAITING_PAYMENT',status='PENDING',
                amount=line['total_minor']//100,additionalFee=(o.snapshot['known_total_minor']-line['total_minor'])//100,fee=0)
        yield ctx,attempt,CanonicalRecord(data),cfg,ids
    finally:
        with ctx[0].begin() as db:
            from api.infrastructure.payluk_escrow_models import PaylukEscrowDispatch
            db.execute(delete(PaylukEscrowDispatch).where(PaylukEscrowDispatch.attempt_id==attempt))
            db.execute(delete(PaylukOrderBinding).where(PaylukOrderBinding.attempt_id==attempt))
            db.execute(delete(PaylukCustomerBinding).where(PaylukCustomerBinding.id.in_(ids)))


def bind(case,**changes):
    ctx,attempt,record,cfg,_=case
    # Seed evidence of the earlier create phase, not a financial/HTTP bypass.
    # Creation-orchestration tests use case directly and issue their own fence.
    from api.infrastructure.payluk_escrow_models import PaylukEscrowDispatch
    from api.infrastructure.payluk_escrows import current, aad as create_aad
    from api.infrastructure.payluk_crypto import seal
    from api.infrastructure.payluk_json import canonical
    from api.infrastructure.payluk_order_bindings import locked_attempt
    with ctx[0].begin() as db:
        locked_attempt(db,ctx[2],attempt)
        if not db.get(PaylukEscrowDispatch,attempt):
            _,_,_,scope,command=current(db,ctx[2],attempt,cfg,7)
            row=PaylukEscrowDispatch(attempt_id=attempt,merchant_id=cfg.PAYLUK_MERCHANT_ID,environment='test',
                credential_scope=scope,command_digest=command,claim_id=uuid4(),state='received',max_delivery_days=7,
                read_attempts=0,submitted_at=utcnow(),updated_at=utcnow())
            row.encrypted_response=seal(canonical(record.data).encode(),create_aad(row),cfg)
            db.add(row)
    with ctx[0].begin() as db:
        return bind_attempt(db,changes.get('buyer',ctx[2]),attempt,changes.get('record',record),config=changes.get('config',cfg),now=changes.get('now'))


def test_binding_is_encrypted_idempotent_and_reconstructed_from_owned_order(case):
    expected=bind(case);assert bind(case)==expected
    ctx,attempt,record,cfg,_=case
    with ctx[0].begin() as db:
        row=db.get(PaylukOrderBinding,attempt)
        assert record.data['paymentToken'] not in row.encrypted_context
        assert db.scalar(select(func.count()).select_from(PaylukOrderBinding).where(PaylukOrderBinding.attempt_id==attempt))==1
        assert load_expected(db,ctx[2],attempt,config=cfg)==expected
        assert db.get(PaymentAttempt,attempt).state=='created'
        assert db.get(CheckoutOrder,db.get(PaymentAttempt,attempt).order_id).status=='payment_pending'
        assert json.loads(open_payload(row.encrypted_context,aad(row),cfg))['reference']==expected.reference


def test_simultaneous_binding_serializes_on_order_and_returns_one_provenance_record(case):
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda _:bind(case),range(2)))
    assert results[0]==results[1]


@pytest.mark.parametrize('key,value',[
    ('purpose','unrelated order'),('isSeller',False),('whoPays','buyer'),('fee',1),('amount',1),
    ('additionalFee',1),('totalQuantity',True),('settlementType','VAULT'),('merchantId',43),
    ('environment','live'),('state','OPENED'),('status','ONGOING')])
def test_initial_escrow_must_match_backend_terms_and_be_unfunded(case,key,value):
    changed=dict(case[2].data);changed[key]=value
    with pytest.raises(CaptureNeedsReview):bind(case,record=CanonicalRecord(changed))


def test_wrong_buyer_cannot_create_binding(case):
    with pytest.raises(HTTPException):bind(case,buyer=case[0][1])


@pytest.mark.parametrize('change',['profile','binding_state','credential','ciphertext'])
def test_changed_quote_order_customer_scope_or_encryption_is_never_rebound(case,change):
    bind(case);ctx,attempt,_,cfg,ids=case
    with ctx[0].begin() as db:
        a=db.get(PaymentAttempt,attempt)
        if change=='profile':db.get(User,ctx[2]).phone='08000000009'
        elif change=='binding_state':db.get(PaylukCustomerBinding,ids[0]).state='review'
        elif change=='ciphertext':db.get(PaylukOrderBinding,attempt).encrypted_context='invalid'
    if change=='credential':cfg=cfg.model_copy(update={'PAYLUK_SECRET_KEY':SecretStr('sk_test_different')})
    with ctx[0].begin() as db:
        with pytest.raises(CaptureNeedsReview):load_expected(db,ctx[2],attempt,config=cfg)


@pytest.mark.parametrize('change',['quote','order'])
def test_database_prevents_mutation_of_bound_quote_and_order(case,change):
    expected=bind(case);ctx,attempt,_,cfg,_=case
    with ctx[0].begin() as db:
        with pytest.raises(DBAPIError):
            with db.begin_nested():
                a=db.get(PaymentAttempt,attempt)
                if change=='quote':
                    value=dict(a.quote);value['quote_id']='changed';a.quote=value
                else:
                    o=db.get(CheckoutOrder,a.order_id);value=copy.deepcopy(o.snapshot);value['items'][0]['total_minor']+=100;o.snapshot=value
                db.flush()
        assert load_expected(db,ctx[2],attempt,config=cfg)==expected


def test_unaccepted_multi_item_pool_is_rejected_without_mutating_immutable_order(case):
    from types import SimpleNamespace
    from api.infrastructure.payluk_order_bindings import context
    ctx,attempt,record,cfg,_=case
    with ctx[0]() as db:
        a=db.get(PaymentAttempt,attempt);o=db.get(CheckoutOrder,a.order_id)
        snapshot=copy.deepcopy(o.snapshot);snapshot['items'].append(copy.deepcopy(snapshot['items'][0]))
        candidate=SimpleNamespace(buyer_id=o.buyer_id,snapshot=snapshot)
        with pytest.raises(CaptureNeedsReview):context(db,a,candidate,record.data['paymentToken'],record.data['id'],cfg)
        assert db.get(PaylukOrderBinding,attempt) is None


def test_initial_expired_attempt_cannot_bind_but_existing_binding_remains_readable_for_recovery(case):
    ctx,attempt,_,cfg,_=case
    with ctx[0]() as db:late=db.get(PaymentAttempt,attempt).expires_at+timedelta(seconds=1)
    with pytest.raises(CaptureNeedsReview):bind(case,now=late)
    expected=bind(case)
    with ctx[0].begin() as db:
        assert load_expected(db,ctx[2],attempt,config=cfg)==expected


def test_populated_binding_blocks_migration_downgrade_and_attempt_deletion(case,monkeypatch):
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    bind(case);ctx,attempt,_,_,_=case
    migration=importlib.import_module('api.v1.database.migrations.versions.c02f20261114a_payluk_order_bindings')
    with ctx[0].begin() as db:
        with pytest.raises(DBAPIError):
            with db.begin_nested():
                monkeypatch.setattr(migration,'op',Operations(MigrationContext.configure(db.connection())))
                migration.downgrade()
        with pytest.raises(DBAPIError):
            with db.begin_nested():db.execute(delete(PaymentAttempt).where(PaymentAttempt.id==attempt))
        assert db.get(PaylukOrderBinding,attempt) is not None


def test_same_escrow_cannot_be_attached_to_another_attempt_even_by_direct_insert(case):
    bind(case);ctx,attempt,_,_,_=case
    with ctx[0].begin() as db:
        old=db.get(PaymentAttempt,attempt);row=db.get(PaylukOrderBinding,attempt)
        with pytest.raises(DBAPIError):
            with db.begin_nested():
                other=PaymentAttempt(id=uuid4(),order_id=old.order_id,client_id=uuid4(),provider=old.provider,
                    reference='mp-'+uuid4().hex,quote=old.quote,fingerprint=old.fingerprint,state='created',created_at=old.created_at,expires_at=old.expires_at)
                db.add(other);db.flush()
                db.add(PaylukOrderBinding(attempt_id=other.id,merchant_id=row.merchant_id,environment=row.environment,
                    escrow_id=row.escrow_id,buyer_binding_id=row.buyer_binding_id,seller_binding_id=row.seller_binding_id,
                    credential_scope=row.credential_scope,context_digest=row.context_digest,encrypted_context=row.encrypted_context,created_at=row.created_at))
                db.flush()
        assert db.get(PaylukOrderBinding,attempt).escrow_id==row.escrow_id


def test_replay_cannot_swap_a_different_escrow_onto_existing_attempt(case):
    expected=bind(case);ctx,attempt,record,cfg,_=case
    changed=dict(record.data);changed.update(id='f'*24,paymentToken='PY_other')
    with pytest.raises(CaptureNeedsReview):bind(case,record=CanonicalRecord(changed))
    with ctx[0].begin() as db:assert load_expected(db,ctx[2],attempt,config=cfg)==expected


def test_new_provider_purpose_uses_product_and_store_names_without_attempt_reference(case):
    ctx,attempt,record,_,_=case
    with ctx[0]() as db:
        a=db.get(PaymentAttempt,attempt);o=db.get(CheckoutOrder,a.order_id)
        label=escrow_purpose(o)
        assert o.snapshot['items'][0]['product_name'][:60] in label
        assert a.reference not in label and str(o.id) not in label
        assert label==record.data['purpose'] and len(label)<=120


def test_new_binding_requires_committed_create_response_not_just_matching_label_and_amount(case):
    ctx,attempt,record,cfg,_=case
    with ctx[0].begin() as db:
        with pytest.raises(CaptureNeedsReview):bind_attempt(db,ctx[2],attempt,record,config=cfg)
        assert db.get(PaylukOrderBinding,attempt) is None


def test_same_product_label_cannot_bind_a_different_escrow_than_saved_create_response(case):
    ctx,attempt,record,cfg,_=case
    # Seed the correct committed create response, then remove only the test's
    # binding to exercise the initial-binding boundary with another resource.
    bind(case)
    with ctx[0].begin() as db:db.execute(delete(PaylukOrderBinding).where(PaylukOrderBinding.attempt_id==attempt))
    wrong=dict(record.data);wrong.update(id='f'*24,paymentToken='PY_other')
    with ctx[0].begin() as db:
        with pytest.raises(CaptureNeedsReview):bind_attempt(db,ctx[2],attempt,CanonicalRecord(wrong),config=cfg)
        assert db.get(PaylukOrderBinding,attempt) is None
