"""Trusted preparation/revalidation. Model inference must run between transactions."""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select

from api.modules.catalog.models import CatalogProduct, CatalogVariant
from api.modules.conversations import service as conversations
from api.modules.conversations.models import ConversationMessage

from .contracts import Context, Message, PublicOffer


def active_buyer(db, buyer_id):
    from api.modules.conversations.participants import active

    if not active(db, buyer_id):
        conversations.reject("Account or guest session unavailable for Marts", 403)


@dataclass(frozen=True)
class Prepared:
    store_id: UUID
    conversation_id: UUID
    negotiation_id: UUID
    buyer_id: UUID
    message_id: UUID
    message_version: int
    epoch: int
    policy_token: str
    product_version: int
    variant_version: int
    offer_marker: tuple
    context: Context


def current_offer(db, neg, conv, store):
    from api.infrastructure.jobs.models import utcnow
    from api.modules.offers.models import Offer
    from api.modules.offers.service import status

    latest = db.scalar(
        select(Offer)
        .where(Offer.negotiation_id == neg.id)
        .order_by(Offer.created_at.desc(), Offer.id.desc())
        .limit(1)
    )
    if not latest:
        return None, ()
    state = status(db, latest, neg, conv, store, utcnow())
    public = None
    if state == "active":
        public = PublicOffer(
            total_minor=latest.total_minor,
            currency="NGN",
            issuer=latest.issuer_kind,
            expires_at=latest.expires_at,
            conditions=latest.terms["conditions"],
        )
    return public, (latest.id, state)


def pending_offer(db, source, message_id, neg, product, variant):
    """Only the immediately preceding server clarification can supply an amount.

    Never mine model prose, earlier products or arbitrary chat history for money.
    Epoch/catalog changes, seller messages and unrelated replies clear this state.
    """
    from .models import Turn

    messages = source["messages"]
    if len(messages) < 2 or messages[-1]["id"] != str(message_id):
        return None
    previous = messages[-2]
    row = db.scalar(
        select(Turn).where(
            Turn.response_message_id == UUID(previous["id"]),
            Turn.negotiation_id == neg.id,
            Turn.queued_epoch == neg.epoch,
            Turn.state == "replied",
        )
    )
    action = row.action if row and isinstance(row.action, dict) else {}
    amount = action.get("pending_offer_minor")
    if (
        action.get("kind") == "clarify"
        and action.get("clarification") == "confirm_quantity_basis"
        and action.get("product_version") == product.version
        and action.get("variant_version") == variant.version
        and type(amount) is int
        and amount > 0
    ):
        return amount
    return None


def prepare(db, user, negotiation_id, message_id):
    active_buyer(db, user.id)
    neg, conv, store = conversations.negotiation(db, user, negotiation_id)
    if not conversations.participants.buyer(db, conv, user):
        conversations.reject("Only this buyer can request interpretation", 403)
    _, policy = conversations.effective(db, store.id, neg.product_id)
    source = conversations.assistant_context(
        db,
        store_id=store.id,
        conversation_id=conv.id,
        negotiation_id=neg.id,
        epoch=neg.epoch,
        policy_token=policy,
    )
    message = db.get(ConversationMessage, message_id)
    latest = db.scalar(
        select(ConversationMessage.id)
        .where(
            ConversationMessage.conversation_id == conv.id,
            ConversationMessage.negotiation_id == neg.id,
            ConversationMessage.author_id == conv.buyer_id,
            ConversationMessage.author_kind == "buyer",
        )
        .order_by(ConversationMessage.created_at.desc(), ConversationMessage.id.desc())
        .limit(1)
    )
    if (
        not message
        or message.id != latest
        or message.conversation_id != conv.id
        or message.negotiation_id != neg.id
        or message.author_id != conv.buyer_id
    ):
        conversations.reject("Choose the latest buyer message for this selection", 409)
    # Fetch only public descriptive selection facts; never serialize ORM pricing fields.
    product = db.get(CatalogProduct, neg.product_id)
    variant = db.get(CatalogVariant, neg.variant_id)
    from api.modules.catalog.models import CatalogUnit

    unit = db.get(CatalogUnit, neg.unit_id)
    from api.modules.catalog import service as catalog

    quote = catalog.quote(db, neg.product_id, neg.variant_id, neg.unit_id, neg.quantity)
    current_text = conversations.message_dict(conv, message)["text"]
    offer, marker = current_offer(db, neg, conv, store)
    values = dict(
        store_name=store.store_name,
        product_name=product.name,
        product_description=product.description[:3000],
        variant_name=(" · ".join(variant.attributes.values()) or "Standard")[:1000],
        quantity=str(neg.quantity),
        unit_name=unit.name,
        latest_buyer_text=current_text,
        current_offer=offer,
        listed_total_minor=quote["total_minor"],
        pending_offer_minor=pending_offer(
            db, source, message.id, neg, product, variant
        ),
    )
    try:
        context = Context(**values)
    except ValueError:
        conversations.reject(
            "This message exceeds the assistant input budget. Try a shorter message.",
            422,
        )
    # Keep only bounded recent data; no IDs, extracted authority claims or private audit.
    recent = []
    for item in reversed(source["messages"]):
        if item["id"] == str(message.id):
            continue
        candidate = Message(speaker=item["author"], text=item["text"])
        try:
            context = Context(**values, history=tuple(reversed(recent + [candidate])))
        except ValueError:
            break
        recent.append(candidate)
        if len(recent) >= 20:
            break
    db.refresh(conv, attribute_names=["message_version"])
    return Prepared(
        store.id,
        conv.id,
        neg.id,
        conv.buyer_id,
        message.id,
        conversations.participants.version(db, conv),
        neg.epoch,
        policy,
        product.version,
        variant.version,
        marker,
        context,
    )


def revalidate(db, user, prepared):
    active_buyer(db, user.id)
    neg, conv, store = conversations.negotiation(db, user, prepared.negotiation_id)
    if (
        not conversations.participants.buyer(db, conv, user)
        or conv.id != prepared.conversation_id
        or store.id != prepared.store_id
    ):
        conversations.reject("Interpretation scope changed", 409)
    conversations.guard_engine(
        db, neg, store, epoch=prepared.epoch, policy_token=prepared.policy_token
    )
    db.refresh(conv, attribute_names=["message_version"])
    product = db.get(CatalogProduct, neg.product_id, populate_existing=True)
    variant = db.get(CatalogVariant, neg.variant_id, populate_existing=True)
    if (
        conversations.participants.version(db, conv) != prepared.message_version
        or product.version != prepared.product_version
        or variant.version != prepared.variant_version
    ):
        conversations.reject(
            "Conversation or product changed; discard interpretation", 409
        )
    from api.modules.catalog import service as catalog

    catalog.quote(db, neg.product_id, neg.variant_id, neg.unit_id, neg.quantity)
    _, marker = current_offer(db, neg, conv, store)
    if marker != prepared.offer_marker:
        conversations.reject("Offer changed; discard interpretation", 409)
    return neg
