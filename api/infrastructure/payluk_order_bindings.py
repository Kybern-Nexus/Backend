"""Internal staging provenance boundary. No HTTP route, provider POST or payment mutation.

Single-line orders only: pooling independently refundable items in one escrow is
not an accepted substitute for item-level holds. Multi-line checkout is rejected
until partner capabilities and multi-escrow collection semantics are accepted.
"""
import hashlib
import hmac
import json
from dataclasses import asdict

from sqlalchemy import select

from api.infrastructure.jobs.models import utcnow
from api.infrastructure.payluk import provider_environment
from api.infrastructure.payluk_api import identifier, minor_units, payment_token
from api.infrastructure.payluk_capture import CaptureNeedsReview, ExpectedCapture
from api.infrastructure.payluk_crypto import open_payload, seal
from api.infrastructure.payluk_models import PaylukCustomerBinding
from api.infrastructure.payluk_order_models import PaylukOrderBinding
from api.infrastructure.payluk_persistence import (
    eligible_user,
    profile_digest,
    staging_config,
    user_profile,
)
from api.modules.commerce import orders, payments
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.payment_models import PaymentAttempt
from api.v1.app.enums.enums import RoleType
from api.v1.app.store.models.store_model import Store
from api.v1.app.user.models.user_model import User


def credential_scope(config):
    provider = staging_config(config,"PAYLUK_STAGING_RECONCILIATION_ENABLED")
    return hmac.new(provider.secret_key.encode(),("payluk:order:v1:"+provider.base_url.rstrip('/')).encode(),hashlib.sha256).hexdigest()


def aad(row):
    return f"payluk:order:v1:{row.attempt_id}:{row.environment}:{row.merchant_id}:{row.escrow_id}:{row.buyer_binding_id}:{row.seller_binding_id}:{row.credential_scope}:{row.context_digest}"


def commercial_context(db, attempt, order, config):
    if attempt.provider != "payluk" or order.buyer_id is None:
        raise CaptureNeedsReview()
    quote = payments.TrustedCheckoutQuote.model_validate({k:v for k,v in attempt.quote.items() if k!='payable_total_minor'})
    if quote.provider != attempt.provider or payments.fingerprint(quote.model_dump(mode='json')) != attempt.fingerprint:
        raise CaptureNeedsReview()
    items = order.snapshot['items']
    if not items or len(items) > 100 or any(sum(v.values()) for v in [quote.buyer_taxes, quote.seller_taxes]):
        raise CaptureNeedsReview()
    keys = {item['key'] for item in items}
    if len(keys) != len(items) or any(set(v) != keys for v in [quote.provider_fees, quote.buyer_taxes, quote.seller_taxes]):
        raise CaptureNeedsReview()
    if not hasattr(order, 'store_id'):
        raise CaptureNeedsReview()
    merchant = db.get(Store,order.store_id).owner_id
    identities=[]
    for user_id in [order.buyer_id,merchant]:
        user=db.get(User,user_id)
        binding=db.scalar(select(PaylukCustomerBinding).where(
            PaylukCustomerBinding.environment==provider_environment(config),PaylukCustomerBinding.merchant_id==config.PAYLUK_MERCHANT_ID,
            PaylukCustomerBinding.user_id==user_id,PaylukCustomerBinding.state=='verified'))
        if (not eligible_user(user) or not binding
            or user_id==merchant and user.role!=RoleType.MERCHANT
            or binding.profile_digest!=profile_digest(user_profile(user),user_id,config)):
            raise CaptureNeedsReview()
        identifier(binding.customer_id)
        identities.append(binding)
    if any(type(item.get('total_minor')) is not int or item['total_minor'] <= 0 for item in items):
        raise CaptureNeedsReview()
    merchandise = sum(item['total_minor'] for item in items)
    total = order.snapshot['known_total_minor']
    if type(merchandise) is not int or type(total) is not int or total<merchandise or attempt.quote['payable_total_minor']!=total:
        raise CaptureNeedsReview()
    if identities[0].customer_id==identities[1].customer_id:
        raise CaptureNeedsReview()
    terms=dict(buyer_id=identities[0].customer_id,seller_id=identities[1].customer_id,reference=attempt.reference,
        merchandise_minor=merchandise,delivery_minor=total-merchandise,seller_fee_minor=sum(quote.provider_fees.values()),
        created_at=attempt.created_at.isoformat(),merchant_id=config.PAYLUK_MERCHANT_ID,
        order_digest=payments.fingerprint({'order_id':str(order.id),'snapshot':order.snapshot,'financial_terms':order.financial_terms,'quote':attempt.quote}))
    return identities,terms


def escrow_purpose(order):
    """Buyer-visible provider label uses product/store names, never private IDs."""
    items = order.snapshot['items']
    if not items:
        raise CaptureNeedsReview()
    first = items[0].get('product_name')
    store_name = order.snapshot.get('store_name')
    if not isinstance(first, str) or not isinstance(store_name, str):
        raise CaptureNeedsReview()
    clean = lambda v, size: ' '.join(''.join(c for c in v if c.isprintable() or c.isspace()).split())[:size]
    first_label = clean(first, 50)
    store_label = clean(store_name, 45)
    if not first_label or not store_label:
        raise CaptureNeedsReview()
    if len(items) == 1:
        return f"{first_label} · {store_label}"
    return f"{first_label} + {len(items) - 1} more · {store_label}"[:120]


def context(db, attempt, order, token, escrow_id, config):
    identities,terms=commercial_context(db,attempt,order,config)
    settlement_type = 'STANDARD' if len(order.snapshot['items']) == 1 else 'MILESTONE'
    expected=ExpectedCapture(escrow_id,token,identities[0].customer_id,identities[1].customer_id,
        terms['reference'],terms['merchandise_minor'],terms['delivery_minor'],terms['seller_fee_minor'],attempt.created_at,config.PAYLUK_MERCHANT_ID,provider_environment(config),settlement_type)
    payload=asdict(expected)
    if expected.environment == 'test':payload.pop('environment')
    if expected.settlement_type == 'STANDARD':payload.pop('settlement_type')
    payload['created_at']=expected.created_at.isoformat()
    payload['order_digest']=terms['order_digest']
    encoded=json.dumps(payload,sort_keys=True,separators=(',',':'))
    return expected,identities,encoded


def locked_attempt(db,buyer_id,attempt_id):
    stub=db.get(PaymentAttempt,attempt_id)
    if not stub:
        raise CaptureNeedsReview()
    order=orders.owned(db,buyer_id,stub.order_id,lock=True)
    attempt=db.scalar(select(PaymentAttempt).where(PaymentAttempt.id==attempt_id).with_for_update().execution_options(populate_existing=True))
    return attempt,order


def bind_attempt(db,buyer_id,attempt_id,escrow,*,config,now=None):
    """Bind an already persisted attempt to a fresh canonical seller-scoped escrow.

    Caller commits this transaction before session dispatch. Financial-policy
    acceptance, provider create/session fences and worker bridge are still required.
    """
    try:
        scope=credential_scope(config);now=now or utcnow()
        attempt,order=locked_attempt(db,buyer_id,attempt_id)
        data=escrow.data
        expected,identities,encoded=context(db,attempt,order,payment_token(data.get('paymentToken')),identifier(data.get('id')),config)
        old=db.get(PaylukOrderBinding,attempt_id)
        # Retain access to already-bound engineering records created before
        # human-readable provider labels; never create new bindings with IDs.
        legacy_purpose=old is not None and data.get('purpose')=='MartsPlaza payment '+attempt.reference
        expected_type = 'STANDARD' if len(order.snapshot['items']) == 1 else 'MILESTONE'
        qty_ok = (
            type(data.get('totalQuantity')) is int and data['totalQuantity'] == 1
            if expected_type == 'STANDARD'
            else data.get('totalQuantity', 1) == 1
        )
        if (data.get('isSeller') is not True or data.get('whoPays')!='seller'
            or data.get('settlementType')!=expected_type or not qty_ok
            or (data.get('purpose')!=escrow_purpose(order) and not legacy_purpose)
            or minor_units(data.get('amount'))!=expected.merchandise_minor
            or minor_units(data.get('additionalFee'))!=expected.delivery_minor
            or minor_units(data.get('fee'))!=expected.seller_fee_minor):
            raise CaptureNeedsReview()
        for key,value in [('environment',provider_environment(config)),('merchantId',config.PAYLUK_MERCHANT_ID),('sellerId',expected.seller_id)]:
            if key in data and (data[key]!=value or key=='merchantId' and type(data[key]) is not int):
                raise CaptureNeedsReview()
        digest=hashlib.sha256(encoded.encode()).hexdigest()
        if old:
            if old.credential_scope!=scope or old.context_digest!=digest or open_payload(old.encrypted_context,aad(old),config)!=encoded.encode():
                raise CaptureNeedsReview()
            return expected
        if attempt.state not in {'created','pending','unknown'} or order.status!='payment_pending' or now>=attempt.expires_at:
            raise CaptureNeedsReview()
        if data.get('state')!='AWAITING_PAYMENT' or data.get('status')!='PENDING':
            raise CaptureNeedsReview()
        # Human-readable descriptions are not unique correlation keys. Require
        # the committed create response for this exact backend attempt instead.
        from api.infrastructure.payluk_escrow_models import PaylukEscrowDispatch
        from api.infrastructure.payluk_escrows import aad as create_aad
        from api.infrastructure.payluk_escrows import current as create_context
        created=db.get(PaylukEscrowDispatch,attempt_id)
        if (not created or created.state not in {'received','verifying'}
            or created.environment!=provider_environment(config) or created.merchant_id!=config.PAYLUK_MERCHANT_ID
            or created.credential_scope!=scope
            or create_context(db,buyer_id,attempt_id,config,created.max_delivery_days)[4]!=created.command_digest):
            raise CaptureNeedsReview()
        source=json.loads(open_payload(created.encrypted_response,create_aad(created),config))
        if (source.get('id')!=expected.escrow_id or source.get('paymentToken')!=expected.token
            or type(data.get('maxDelivery')) is not int or data['maxDelivery']!=created.max_delivery_days
            or data.get('deliveryTimeline')!='days'):
            raise CaptureNeedsReview()
        row=PaylukOrderBinding(attempt_id=attempt.id,merchant_id=config.PAYLUK_MERCHANT_ID,environment=provider_environment(config),escrow_id=expected.escrow_id,
            buyer_binding_id=identities[0].id,seller_binding_id=identities[1].id,credential_scope=scope,context_digest=digest,created_at=now)
        row.encrypted_context=seal(encoded.encode(),aad(row),config)
        db.add(row);db.flush()
        return expected
    except (ValueError,TypeError,KeyError,AttributeError):
        raise CaptureNeedsReview() from None


def load_expected(db,buyer_id,attempt_id,*,config):
    """Revalidate current order/customer/quote provenance before read-only collection.

    Expired attempts may be read for recovery; this never authorizes late funding.
    """
    try:
        scope=credential_scope(config)
        attempt,order=locked_attempt(db,buyer_id,attempt_id)
        row=db.get(PaylukOrderBinding,attempt_id)
        if not row or row.credential_scope!=scope or row.merchant_id!=config.PAYLUK_MERCHANT_ID or row.environment!=provider_environment(config):
            raise CaptureNeedsReview()
        raw=open_payload(row.encrypted_context,aad(row),config)
        if hashlib.sha256(raw).hexdigest()!=row.context_digest:
            raise CaptureNeedsReview()
        saved=json.loads(raw)
        expected,identities,encoded=context(db,attempt,order,saved['token'],saved['escrow_id'],config)
        if raw!=encoded.encode() or [b.id for b in identities]!=[row.buyer_binding_id,row.seller_binding_id]:
            raise CaptureNeedsReview()
        return expected
    except (ValueError,TypeError,KeyError,AttributeError):
        raise CaptureNeedsReview() from None


def locked_historical_attempt(db, buyer_id, attempt_id):
    """Worker-only ownership lock; current eligibility is not funding history."""
    stub = db.get(PaymentAttempt, attempt_id)
    if not stub:
        raise CaptureNeedsReview()
    db.scalar(select(User).where(User.id == buyer_id).with_for_update(read=True).execution_options(populate_existing=True))
    order = db.scalar(select(CheckoutOrder).where(CheckoutOrder.id == stub.order_id, CheckoutOrder.buyer_id == buyer_id)
        .with_for_update().execution_options(populate_existing=True))
    if not order:
        raise CaptureNeedsReview()
    attempt = db.scalar(select(PaymentAttempt).where(PaymentAttempt.id == attempt_id)
        .with_for_update().execution_options(populate_existing=True))
    return attempt, order


def historical_expected(db, buyer_id, attempt_id, *, config, lock_rows=True):
    """Read only a previously sealed binding; never adopt changed customer IDs.

    Existing funding can be accounted for after profile changes. This does not
    authorize new escrow/session creation or current-account fulfilment.
    """
    from datetime import datetime
    try:
        scope = credential_scope(config)
        if lock_rows:
            attempt, order = locked_historical_attempt(db, buyer_id, attempt_id)
        else:
            # Commerce callers already serialize the original order. Reading its
            # immutable payment binding must not acquire buyer-then-order locks
            # after they have acquired order-then-buyer financial locks.
            attempt = db.get(PaymentAttempt, attempt_id)
            order = db.get(CheckoutOrder, attempt.order_id) if attempt else None
            if not order or order.buyer_id != buyer_id:
                raise CaptureNeedsReview()
        row = db.get(PaylukOrderBinding, attempt_id)
        if not row or row.environment != provider_environment(config) or row.merchant_id != config.PAYLUK_MERCHANT_ID or row.credential_scope != scope:
            raise CaptureNeedsReview()
        raw = open_payload(row.encrypted_context, aad(row), config)
        if hashlib.sha256(raw).hexdigest() != row.context_digest:
            raise CaptureNeedsReview()
        saved = json.loads(raw)
        digest = saved.pop('order_digest')
        if digest != payments.fingerprint({'order_id': str(order.id), 'snapshot': order.snapshot,
            'financial_terms': order.financial_terms, 'quote': attempt.quote}):
            raise CaptureNeedsReview()
        saved['created_at'] = datetime.fromisoformat(saved['created_at'])
        expected = ExpectedCapture(**saved)
        if expected.environment != row.environment:raise CaptureNeedsReview()
        quote = payments.TrustedCheckoutQuote.model_validate({k: v for k, v in attempt.quote.items() if k != 'payable_total_minor'})
        items = order.snapshot['items']
        expected_merchandise = sum(item['total_minor'] for item in items) if items else -1
        expected_keys = {item['key'] for item in items}
        if (attempt.provider != 'payluk' or quote.provider != 'payluk'
            or payments.fingerprint(quote.model_dump(mode='json')) != attempt.fingerprint
            or expected.reference != attempt.reference or expected.created_at != attempt.created_at
            or expected.escrow_id != row.escrow_id or expected.merchant_id != config.PAYLUK_MERCHANT_ID
            or not items or expected.merchandise_minor != expected_merchandise
            or expected.delivery_minor != order.snapshot['known_total_minor'] - expected_merchandise
            or attempt.quote['payable_total_minor'] != order.snapshot['known_total_minor']
            or expected.seller_fee_minor != sum(quote.provider_fees.values())
            or any(sum(values.values()) for values in [quote.buyer_taxes, quote.seller_taxes])
            or any(set(values) != expected_keys for values in [quote.provider_fees, quote.buyer_taxes, quote.seller_taxes])):
            raise CaptureNeedsReview()
        for binding_id, customer_id in [(row.buyer_binding_id, expected.buyer_id), (row.seller_binding_id, expected.seller_id)]:
            customer = db.get(PaylukCustomerBinding, binding_id)
            if (not customer or customer.environment != provider_environment(config) or customer.merchant_id != config.PAYLUK_MERCHANT_ID
                or customer.customer_id != customer_id or binding_id == row.buyer_binding_id and customer.user_id != order.buyer_id):
                raise CaptureNeedsReview()
        return expected
    except (ValueError, TypeError, KeyError, AttributeError):
        raise CaptureNeedsReview() from None


def historical_create_digest(db, buyer_id, attempt_id, config, days):
    """Reconstruct the original escrow command without current profile data."""
    from api.infrastructure.payluk_escrows import digest
    historical_expected(db, buyer_id, attempt_id, config=config)
    _, order = locked_historical_attempt(db, buyer_id, attempt_id)
    row = db.get(PaylukOrderBinding, attempt_id)
    saved = json.loads(open_payload(row.encrypted_context, aad(row), config))
    terms = {k: v for k, v in saved.items() if k not in {'token', 'escrow_id'}}
    terms['purpose'] = escrow_purpose(order)
    return digest(terms, row.credential_scope, days)
