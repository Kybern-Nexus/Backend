"""Authority remains structured; free conversation text never changes a deal."""

from datetime import timedelta
from uuid import uuid4
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from fastapi import HTTPException
from api.v1.app.store.models.store_model import Store
from api.v1.app.enums.enums import StoreStatus, RoleType
from api.modules.catalog.models import CatalogProduct
from api.modules.catalog import service as catalog
from api.infrastructure.jobs.models import utcnow
from api.infrastructure.jobs.service import schedule, cancel_deadline
from .models import (
    Conversation,
    PolicyVersion,
    NegotiationSession as Negotiation,
    ConversationMessage as Message,
    ContextFact,
    SellerReview,
)
from .schemas import Rules
from . import participants
from .crypto import binding, seal, open_text


def reject(message="Conversation not found", status=404):
    raise HTTPException(status, message)


def active(store):
    return store.deleted_at is None and store.store_status == StoreStatus.ACTIVE


def access(db, user, ident, *, write=False, not_found="Conversation not found"):
    conversation = db.get(Conversation, ident)
    if not conversation:
        reject(not_found)
    query = select(Store).where(Store.id == conversation.store_id)
    if write:
        query = query.with_for_update(read=True)
    store = db.scalar(query.execution_options(populate_existing=True))
    if (
        not store
        or user.id != store.owner_id
        and not participants.buyer(db, conversation, user)
    ):
        reject(not_found)
    if write:
        if not active(store):
            reject("Store is unavailable", 409)
        participants.lock(db, conversation)
        conversation = db.scalar(
            select(Conversation)
            .where(Conversation.id == ident)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    return conversation, store


def new_relationship(db, user, store_id):
    store = db.scalar(
        select(Store).where(Store.id == store_id).with_for_update(read=True)
    )
    if not store or not active(store):
        reject("Store not found")
    if store.owner_id == user.id:
        reject("Choose another store", 422)
    existing = db.scalar(
        select(Conversation)
        .where(
            Conversation.store_id == store.id,
            Conversation.buyer_id.in_(participants.identities(db, user.id)),
        )
        .order_by(Conversation.created_at, Conversation.id)
        .limit(1)
    )
    if existing:
        return existing
    db.execute(
        insert(Conversation)
        .values(id=uuid4(), store_id=store.id, buyer_id=user.id)
        .on_conflict_do_nothing(index_elements=["store_id", "buyer_id"])
    )
    return db.scalar(
        select(Conversation).where(
            Conversation.store_id == store.id, Conversation.buyer_id == user.id
        )
    )


def latest(db, store_id, product_id=None):
    return db.scalar(
        select(PolicyVersion)
        .where(
            PolicyVersion.store_id == store_id, PolicyVersion.product_id == product_id
        )
        .order_by(PolicyVersion.version.desc())
        .limit(1)
    )


def effective(db, store_id, product_id=None):
    root = latest(db, store_id)
    override = latest(db, store_id, product_id) if product_id else None
    values = root.rules if root else Rules().model_dump()
    rules = Rules.model_validate({**values, **(override.rules if override else {})})
    return (
        rules,
        f"defaults-v1:{root.version if root else 0}:{override.version if override else 0}",
    )


def pending(db, ident):
    return bool(
        db.scalar(
            select(SellerReview.id)
            .where(
                SellerReview.negotiation_id == ident, SellerReview.state == "pending"
            )
            .limit(1)
        )
    )


def can_act(db, neg, store):
    rules, token = effective(db, store.id, neg.product_id)
    return bool(
        neg.state == "open"
        and neg.controller == "pricepal"
        and rules.automatic_sales
        and active(store)
        and store.accepting_orders
        and not pending(db, neg.id)
    )


def guard_engine(db, neg, store, *, epoch, policy_token):
    # Reacquire and refresh in the committing transaction, never trust the ORM
    # objects captured before a model/network call. Keep locks through commit.
    conv = db.get(Conversation, neg.conversation_id)
    if not conv or conv.store_id != store.id:
        reject("Authority changed", 409)
    current_store = db.scalar(
        select(Store)
        .where(Store.id == store.id)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    participants.lock(db, conv)
    db.scalar(select(Conversation).where(Conversation.id == conv.id).with_for_update())
    current = db.scalar(
        select(Negotiation)
        .where(Negotiation.id == neg.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if (
        not current
        or current.epoch != epoch
        or effective(db, current_store.id, current.product_id)[1] != policy_token
        or not can_act(db, current, current_store)
    ):
        reject("Authority changed; discard the pending assistant result", 409)
    return current


def expected(neg, epoch):
    if neg.state != "open" or neg.epoch != epoch:
        reject("Negotiation changed; refresh before continuing", 409)


def bump(neg):
    neg.epoch += 1
    neg.control_token = uuid4()


def timer(db, neg, store, now):
    if neg.deadline_id:
        cancel_deadline(db, neg.deadline_id)
    neg.deadline_id = None
    if neg.controller == "seller" and neg.state == "open":
        rules, _ = effective(db, store.id, neg.product_id)
        deadline = schedule(
            db,
            "conversations.handback",
            {"negotiation_id": neg.id, "control_token": neg.control_token},
            (neg.last_seller_activity or now)
            + timedelta(minutes=rules.handback_minutes),
        )
        neg.deadline_id = deadline.id


def write_policy(db, user, body):
    if user.role != RoleType.MERCHANT:
        reject("Merchant access required", 403)
    store = db.scalar(
        select(Store)
        .where(Store.owner_id == user.id, Store.deleted_at.is_(None))
        .with_for_update()
    )
    if not store or not active(store):
        reject("Store not found")
    if body.product_id:
        product = db.get(CatalogProduct, body.product_id)
        if not product or product.store_id != store.id:
            reject("Product not found")
    previous = latest(db, store.id, body.product_id)
    if body.expected_version != (previous.version if previous else 0):
        reject("Policy changed; refresh before saving", 409)
    policy = PolicyVersion(
        store_id=store.id,
        product_id=body.product_id,
        version=body.expected_version + 1,
        rules=body.rules.model_dump(mode="json", exclude_unset=bool(body.product_id)),
        actor_id=user.id,
    )
    db.add(policy)
    db.flush()
    query = (
        select(Negotiation)
        .join(Conversation, Conversation.id == Negotiation.conversation_id)
        .where(Conversation.store_id == store.id, Negotiation.state == "open")
        .with_for_update(of=Negotiation)
    )
    if body.product_id:
        query = query.where(Negotiation.product_id == body.product_id)
    for neg in db.scalars(query.execution_options(populate_existing=True)):
        bump(neg)
        timer(db, neg, store, utcnow())
    return policy


def negotiation(db, user, ident, *, not_found="Negotiation not found"):
    row = db.get(Negotiation, ident)
    if not row:
        reject(not_found)
    conv, store = access(
        db, user, row.conversation_id, write=True, not_found=not_found
    )
    row = db.scalar(
        select(Negotiation)
        .where(Negotiation.id == ident)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return row, conv, store


def start(db, user, conversation_id, body):
    conv, store = access(db, user, conversation_id, write=True)
    if not participants.buyer(db, conv, user):
        reject("Only this buyer can start a negotiation", 403)
    product = catalog.public_product(db, body.product_id)
    if product.store_id != store.id:
        reject("Product not found")
    catalog.quote(db, body.product_id, body.variant_id, body.unit_id, body.quantity)
    row = Negotiation(
        id=uuid4(),
        conversation_id=conv.id,
        product_id=body.product_id,
        variant_id=body.variant_id,
        unit_id=body.unit_id,
        quantity=body.quantity,
        state="open",
        controller="pricepal",
        epoch=1,
        control_token=uuid4(),
    )
    db.add(row)
    db.flush()
    return row


def message_dict(conv, message):
    return {
        "id": str(message.id),
        "negotiation_id": str(message.negotiation_id)
        if message.negotiation_id
        else None,
        "author": message.author_kind,
        "text": open_text(
            message.ciphertext,
            binding(
                conv,
                message.id,
                "message:"
                + message.author_kind
                + ":"
                + str(message.negotiation_id or "-"),
                message.author_id,
            ),
        ),
        "created_at": message.created_at,
    }


def append(db, conv, author_id, kind, text, *, client_id=None, negotiation_id=None):
    row = Message(
        id=uuid4(),
        conversation_id=conv.id,
        negotiation_id=negotiation_id,
        author_id=author_id,
        author_kind=kind,
        client_id=client_id or uuid4(),
    )
    row.ciphertext = seal(
        text,
        binding(
            conv,
            row.id,
            "message:" + kind + ":" + str(negotiation_id or "-"),
            author_id,
        ),
    )
    db.add(row)
    db.flush()
    return row


def post_message(db, user, ident, body):
    conv, store = access(db, user, ident, write=True)
    if body.negotiation_id:
        target = db.get(Negotiation, body.negotiation_id)
        if not target or not participants.contains(db, conv, target.conversation_id):
            reject("Negotiation not found")
        conv, store = access(db, user, target.conversation_id, write=True)
    author = user.id if user.id == store.owner_id else conv.buyer_id
    previous = db.scalar(
        select(Message).where(
            Message.conversation_id == conv.id,
            Message.author_id == author,
            Message.client_id == body.client_id,
        )
    )
    if previous:
        if (
            previous.negotiation_id != body.negotiation_id
            or message_dict(conv, previous)["text"] != body.text
        ):
            reject("Message command already used for different content", 409)
        return previous
    seller = user.id == store.owner_id
    if body.negotiation_id:
        neg = db.scalar(
            select(Negotiation)
            .where(
                Negotiation.id == body.negotiation_id,
                Negotiation.conversation_id == conv.id,
            )
            .with_for_update()
        )
        if not neg:
            reject("Negotiation not found")
        if neg.state != "open":
            reject(
                "This negotiation is closed; start another in this conversation", 409
            )
        if seller:
            expected(neg, body.expected_epoch)
            if neg.controller != "manual":
                neg.controller = "seller"
            neg.last_seller_activity = utcnow()
            bump(neg)
            timer(db, neg, store, neg.last_seller_activity)
    row = append(
        db,
        conv,
        author,
        "seller" if seller else "buyer",
        body.text,
        client_id=body.client_id,
        negotiation_id=body.negotiation_id,
    )
    from api.modules.dialogue.queue import queue_message

    queue_message(db, row, conv, store)
    return row


def control(db, user, ident, body, *, now=None):
    now = now or utcnow()
    neg, conv, store = negotiation(db, user, ident)
    expected(neg, body.expected_epoch)
    if body.action != "close" and user.id != store.owner_id:
        reject("Seller control required", 403)
    if body.action == "resume":
        rules, _ = effective(db, store.id, neg.product_id)
        if (
            not rules.automatic_sales
            or not store.accepting_orders
            or pending(db, neg.id)
        ):
            reject("Resolve review and allow automatic sales before resuming", 409)
        neg.controller = "pricepal"
    elif body.action == "close":
        # Read before changing controller fields: query autoflush must never
        # publish a state change without its matching epoch/token advancement.
        reviews = list(
            db.scalars(
                select(SellerReview).where(
                    SellerReview.negotiation_id == neg.id,
                    SellerReview.state == "pending",
                )
            )
        )
        neg.state = "closed"
        for review in reviews:
            review.state = "withdrawn"
    else:
        neg.controller = "manual" if body.action == "manual" else "seller"
        neg.last_seller_activity = now
    bump(neg)
    timer(db, neg, store, now)
    append(
        db,
        conv,
        user.id,
        "system",
        {
            "resume": "Marts can continue within the store’s permissions.",
            "close": "This negotiation was closed. The store conversation remains open.",
            "manual": "The seller retained manual control.",
            "takeover": "The seller took over this negotiation.",
        }[body.action],
        negotiation_id=neg.id,
    )
    return neg


def handback(db, event, *, now=None):
    now = now or utcnow()
    ident = event.refs["negotiation_id"]
    row = db.get(Negotiation, ident)
    if not row:
        return
    conv = db.get(Conversation, row.conversation_id)
    if not conv:
        return
    # Same Store -> Conversation -> Negotiation ordering as participant commands.
    store = db.scalar(
        select(Store).where(Store.id == conv.store_id).with_for_update(read=True)
    )
    participants.lock(db, conv)
    db.scalar(select(Conversation).where(Conversation.id == conv.id).with_for_update())
    neg = db.scalar(
        select(Negotiation)
        .where(Negotiation.id == row.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if (
        str(neg.control_token) != event.refs["control_token"]
        or neg.state != "open"
        or neg.controller != "seller"
    ):
        return
    rules, _ = effective(db, store.id, neg.product_id)
    due = neg.last_seller_activity + timedelta(minutes=rules.handback_minutes)
    if now < due:
        timer(db, neg, store, now)
        return
    if (
        not active(store)
        or not store.accepting_orders
        or not rules.automatic_sales
        or pending(db, neg.id)
    ):
        return
    neg.controller = "pricepal"
    bump(neg)
    neg.deadline_id = None
    append(
        db,
        conv,
        store.owner_id,
        "system",
        "Marts is back and can continue within the store’s permissions.",
        negotiation_id=neg.id,
    )


def request_review(db, user, ident, body):
    neg, conv, store = negotiation(db, user, ident)
    expected(neg, body.expected_epoch)
    if not participants.buyer(db, conv, user):
        reject("Buyer consent is required", 403)
    if body.consent_to_wait is not True:
        reject("Agree to wait before requesting review", 422)
    if pending(db, neg.id):
        reject("Review is already pending", 409)
    row = SellerReview(
        id=uuid4(),
        negotiation_id=neg.id,
        buyer_id=conv.buyer_id,
        state="pending",
        consented_at=utcnow(),
    )
    db.add(row)
    bump(neg)
    if neg.deadline_id:
        cancel_deadline(db, neg.deadline_id)
        neg.deadline_id = None
    append(
        db,
        conv,
        user.id,
        "system",
        "The buyer agreed to wait for seller review. No deal or stock reservation has been created.",
        negotiation_id=neg.id,
    )
    db.flush()
    from api.modules.notifications.seller_reviews import publish

    publish(db, row)
    return row


def decide_review(db, user, ident, body):
    review = db.get(SellerReview, ident)
    if not review:
        reject("Review not found")
    neg, conv, store = negotiation(
        db, user, review.negotiation_id, not_found="Review not found"
    )
    expected(neg, body.expected_epoch)
    if user.id != store.owner_id:
        reject("Seller confirmation required", 403)
    review = db.scalar(
        select(SellerReview)
        .where(SellerReview.id == review.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if review.state != "pending":
        reject("Review already resolved", 409)
    neg.last_seller_activity = utcnow()
    if neg.controller != "manual":
        neg.controller = "seller"
    review.state = "approved" if body.decision == "approve" else "declined"
    review.decided_by = user.id
    if body.decision == "approve":
        review.approved_total_minor = body.total_minor
        review.conditions = body.conditions
        review.expires_at = utcnow() + timedelta(hours=24)
    bump(neg)
    timer(db, neg, store, utcnow())
    append(
        db,
        conv,
        user.id,
        "system",
        "The seller recorded a scoped approval. A deal summary still requires explicit buyer acceptance."
        if body.decision == "approve"
        else "The seller declined the review request.",
        negotiation_id=neg.id,
    )
    from api.modules.notifications.seller_reviews import publish

    publish(db, review)
    return review


def withdraw_review(db, user, ident, epoch):
    row = db.get(SellerReview, ident)
    if not row:
        reject("Review not found")
    neg, conv, store = negotiation(
        db, user, row.negotiation_id, not_found="Review not found"
    )
    expected(neg, epoch)
    row = db.scalar(
        select(SellerReview)
        .where(SellerReview.id == row.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if participants.buyer(db, conv, user) and row.state == "pending":
        row.state = "withdrawn"
    elif user.id == store.owner_id and row.state == "approved":
        row.state = "revoked"
    else:
        reject("This review cannot be withdrawn by this participant", 409)
    bump(neg)
    timer(db, neg, store, utcnow())
    from api.modules.notifications.seller_reviews import publish

    publish(db, row)
    return row


def fact(db, user, ident, body):
    conv, store = access(db, user, ident, write=True)
    source = db.get(Message, body.source_message_id)
    if (
        not source
        or not participants.contains(db, conv, source.conversation_id)
        or source.author_kind == "system"
    ):
        reject("Source message not found")
    conv, store = access(db, user, source.conversation_id, write=True)
    row = ContextFact(
        id=uuid4(), conversation_id=conv.id, source_message_id=source.id, kind=body.kind
    )
    row.ciphertext = seal(
        body.text,
        binding(
            conv, row.id, "fact:" + str(source.id) + ":" + row.kind, source.author_id
        ),
    )
    db.add(row)
    db.flush()
    return row


def confirm_fact(db, user, ident):
    row = db.get(ContextFact, ident)
    if not row:
        reject("Fact not found")
    conv, store = access(
        db, user, row.conversation_id, write=True, not_found="Fact not found"
    )
    source = db.get(Message, row.source_message_id)
    author = user.id if user.id == store.owner_id else conv.buyer_id
    if source.author_id != author:
        reject("Only the source speaker can confirm this interpretation", 403)
    row.confirmed_by = author
    row.confirmed_at = utcnow()
    return row


def review_dict(row):
    return {
        "id": str(row.id),
        "negotiation_id": str(row.negotiation_id),
        "status": row.state,
        "consented_at": row.consented_at,
        "approved_total_minor": row.approved_total_minor,
        "conditions": row.conditions,
        "expires_at": row.expires_at,
        "creates_agreement": False,
        "reserves_stock": False,
    }


def negotiation_dict(db, row, store):
    from api.modules.catalog.models import CatalogProduct, CatalogVariant, CatalogUnit
    from api.modules.media.service import trusted_gallery

    product = db.get(CatalogProduct, row.product_id)
    variant = db.get(CatalogVariant, row.variant_id)
    unit = db.get(CatalogUnit, row.unit_id)
    _, token = effective(db, store.id, row.product_id)
    photos = trusted_gallery(db, product) if product else []
    photo_url = (
        photos[0]["url"]
        if photos
        else (product.image_url if getattr(product, "image_url", None) else None)
    )
    return {
        "id": str(row.id),
        "product_id": str(row.product_id),
        "product_name": product.name if product else "Product unavailable",
        "image_url": photo_url,
        "variant_name": " · ".join(variant.attributes.values())
        if variant and variant.attributes
        else "Standard",
        "unit_name": unit.name if unit else "unit",
        "variant_id": str(row.variant_id),
        "unit_id": str(row.unit_id),
        "quantity": str(row.quantity),
        "state": row.state,
        "controller": row.controller,
        "epoch": row.epoch,
        "policy_token": token,
        "pricepal_can_act": can_act(db, row, store),
        "reviews": [
            review_dict(r)
            for r in db.scalars(
                select(SellerReview)
                .where(SellerReview.negotiation_id == row.id)
                .order_by(SellerReview.created_at)
            )
        ],
    }


def assistant_context(
    db, *, store_id, conversation_id, negotiation_id, epoch, policy_token
):
    """Trusted worker entry point. Store scope is assigned by the server, not a model.

    Load context under the guard, release the transaction before external inference,
    then reacquire guard_engine before any resulting action can commit.
    """
    conv = db.get(Conversation, conversation_id)
    neg = db.get(Negotiation, negotiation_id)
    store = db.get(Store, store_id)
    if (
        not conv
        or not neg
        or not store
        or conv.store_id != store_id
        or neg.conversation_id != conv.id
    ):
        reject("Context not found")
    guard_engine(db, neg, store, epoch=epoch, policy_token=policy_token)
    messages = list(
        db.scalars(
            select(Message)
            .where(Message.conversation_id.in_(participants.group(db, conv)))
            .order_by(Message.created_at.desc(), Message.id.desc())
            .limit(50)
        )
    )
    facts = []
    for fact in db.scalars(
        select(ContextFact)
        .where(ContextFact.conversation_id.in_(participants.group(db, conv)))
        .order_by(ContextFact.created_at.desc(), ContextFact.id)
        .limit(50)
    ):
        source = db.get(Message, fact.source_message_id)
        facts.append(
            {
                "id": str(fact.id),
                "source_message_id": str(source.id),
                "kind": fact.kind,
                "text": open_text(
                    fact.ciphertext,
                    binding(
                        db.get(Conversation, fact.conversation_id),
                        fact.id,
                        "fact:" + str(source.id) + ":" + fact.kind,
                        source.author_id,
                    ),
                ),
                "speaker_confirmed": fact.confirmed_by is not None,
                "confers_pricing_authority": False,
            }
        )
    return {
        "conversation_id": str(conv.id),
        "messages": [
            message_dict(db.get(Conversation, m.conversation_id), m)
            for m in reversed(messages)
        ],
        "facts": facts,
    }
