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
from api.infrastructure.payluk_capture import ExpectedCapture, CaptureNeedsReview
from api.infrastructure.payluk_crypto import seal, open_payload
from api.infrastructure.payluk_models import PaylukCustomerBinding
from api.infrastructure.payluk_order_models import PaylukOrderBinding
from api.infrastructure.payluk_persistence import staging_config, eligible_user, user_profile, profile_digest
from api.infrastructure.payluk_api import identifier, payment_token, minor_units
from api.modules.commerce import orders, payments
from api.modules.commerce.order_models import CheckoutOrder
from api.modules.commerce.payment_models import PaymentAttempt
from api.v1.app.store.models.store_model import Store
from api.v1.app.user.models.user_model import User
from api.v1.app.enums.enums import RoleType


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
    # Preserve item-level isolation; this internal prototype never pools lines.
    if len(items)!=1 or any(sum(v.values()) for v in [quote.buyer_taxes,quote.seller_taxes]):
        raise CaptureNeedsReview()
    keys={items[0]['key']}
    if any(set(v)!=keys for v in [quote.provider_fees,quote.buyer_taxes,quote.seller_taxes]):
        raise CaptureNeedsReview()
    merchant = db.get(Store,order.store_id).owner_id
    identities=[]
    for user_id in [order.buyer_id,merchant]:
        user=db.get(User,user_id)
        binding=db.scalar(select(PaylukCustomerBinding).where(
            PaylukCustomerBinding.environment=='test',PaylukCustomerBinding.merchant_id==config.PAYLUK_MERCHANT_ID,
            PaylukCustomerBinding.user_id==user_id,PaylukCustomerBinding.state=='verified'))
        if (not eligible_user(user) or not binding
            or user_id==merchant and user.role!=RoleType.MERCHANT
            or binding.profile_digest!=profile_digest(user_profile(user),user_id,config)):
            raise CaptureNeedsReview()
        identifier(binding.customer_id)
        identities.append(binding)
    merchandise=items[0]['total_minor'];total=order.snapshot['known_total_minor']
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
    items=order.snapshot['items']
    if len(items)!=1:raise CaptureNeedsReview()
    names=[]
    for key,size in [('product_name',60),('store_name',45)]:
        value=items[0].get(key) if key=='product_name' else order.snapshot.get(key)
        if not isinstance(value,str):raise CaptureNeedsReview()
        label=' '.join(''.join(c for c in value if c.isprintable() or c.isspace()).split())
        if not label:raise CaptureNeedsReview()
        names.append(label[:size])
    return ' · '.join(names)


def context(db, attempt, order, token, escrow_id, config):
    identities,terms=commercial_context(db,attempt,order,config)
    expected=ExpectedCapture(escrow_id,token,identities[0].customer_id,identities[1].customer_id,
        terms['reference'],terms['merchandise_minor'],terms['delivery_minor'],terms['seller_fee_minor'],attempt.created_at,config.PAYLUK_MERCHANT_ID)
    payload=asdict(expected);payload['created_at']=expected.created_at.isoformat()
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
        if (data.get('isSeller') is not True or data.get('whoPays')!='seller'
            or data.get('settlementType')!='STANDARD' or type(data.get('totalQuantity')) is not int or data['totalQuantity']!=1
            or (data.get('purpose')!=escrow_purpose(order) and not legacy_purpose)
            or minor_units(data.get('amount'))!=expected.merchandise_minor
            or minor_units(data.get('additionalFee'))!=expected.delivery_minor
            or minor_units(data.get('fee'))!=expected.seller_fee_minor):
            raise CaptureNeedsReview()
        for key,value in [('environment','test'),('merchantId',config.PAYLUK_MERCHANT_ID),('sellerId',expected.seller_id)]:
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
        from api.infrastructure.payluk_escrows import aad as create_aad, current as create_context
        created=db.get(PaylukEscrowDispatch,attempt_id)
        if (not created or created.state not in {'received','verifying'}
            or created.environment!='test' or created.merchant_id!=config.PAYLUK_MERCHANT_ID
            or created.credential_scope!=scope
            or create_context(db,buyer_id,attempt_id,config,created.max_delivery_days)[4]!=created.command_digest):
            raise CaptureNeedsReview()
        source=json.loads(open_payload(created.encrypted_response,create_aad(created),config))
        if (source.get('id')!=expected.escrow_id or source.get('paymentToken')!=expected.token
            or type(data.get('maxDelivery')) is not int or data['maxDelivery']!=created.max_delivery_days
            or data.get('deliveryTimeline')!='days'):
            raise CaptureNeedsReview()
        row=PaylukOrderBinding(attempt_id=attempt.id,merchant_id=config.PAYLUK_MERCHANT_ID,environment='test',escrow_id=expected.escrow_id,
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
        if not row or row.credential_scope!=scope or row.merchant_id!=config.PAYLUK_MERCHANT_ID or row.environment!='test':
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
