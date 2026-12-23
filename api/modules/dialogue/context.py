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

    # Gather safe public store fulfilment, active variants, and return policy summaries (zero private floors).
    store_fulfilment = ""
    try:
        from api.modules.commerce import fulfilment as store_fulfilment_mod

        f_public = store_fulfilment_mod.public_view(db, store)
        terms = (f_public or {}).get("terms") or {}
        d_terms = terms.get("delivery") or {}
        p_terms = terms.get("pickup") or {}
        f_parts = []
        if d_terms.get("enabled"):
            cov = d_terms.get("coverage")
            d_states = d_terms.get("states") or []
            where = (
                "nationwide across Nigeria"
                if cov == "nationwide"
                else (
                    f"to {', '.join(d_states[:8])}"
                    + (" and more" if len(d_states) > 8 else "")
                    if d_states
                    else "to supported Nigerian states"
                )
            )
            min_d, max_d = d_terms.get("estimated_min_days"), d_terms.get("estimated_max_days")
            eta = f" ({min_d}–{max_d} days)" if min_d and max_d else ""
            f_parts.append(f"Delivery is available {where}{eta}.")
        if p_terms.get("enabled"):
            ready_d = p_terms.get("ready_within_days")
            ready_txt = f" (ready within {ready_d} day{'s' if ready_d != 1 else ''})" if ready_d else ""
            f_parts.append(f"Store pickup is available{ready_txt}.")
        if not f_parts:
            f_parts.append("Fulfilment options are confirmed at checkout.")
        store_fulfilment = " ".join(f_parts)[:600]
    except Exception:
        store_fulfilment = ""

    available_variants = ""
    try:
        v_rows = list(
            db.scalars(
                select(CatalogVariant)
                .where(
                    CatalogVariant.product_id == product.id,
                    CatalogVariant.active.is_(True),
                )
                .order_by(CatalogVariant.sku)
                .limit(12)
            )
        )
        if len(v_rows) > 1:
            from . import responses as dlg_responses

            v_parts = []
            for vr in v_rows:
                v_label = " · ".join(vr.attributes.values()) or vr.sku or "Option"
                v_asking, _ = catalog.effective(product, vr)
                in_stock = vr.on_hand_base > vr.reserved_base
                v_parts.append(
                    f"{v_label} ({dlg_responses.money(v_asking)}, {'in stock' if in_stock else 'out of stock'})"
                )
            available_variants = "; ".join(v_parts)[:1000]
    except Exception:
        available_variants = ""

    return_policy_summary = "MartsPlaza Buyer Protection covers faulty, damaged, wrong, or undelivered items."
    try:
        from api.modules.commerce import returns as returns_mod

        rp = returns_mod.public_policy(db, store.id)
        if rp and rp.get("change_of_mind_accepted"):
            days = rp.get("window_days") or 3
            return_policy_summary = (
                f"Change-of-mind returns accepted within {days} days. "
                + return_policy_summary
            )[:400]
    except Exception:
        return_policy_summary = "MartsPlaza Buyer Protection covers faulty, damaged, wrong, or undelivered items."

    avail_qty = max(0, variant.on_hand_base - variant.reserved_base)
    avail_text = (
        f"{str(avail_qty).rstrip('0').rstrip('.') if '.' in str(avail_qty) else avail_qty} {product.base_unit} available"
        if avail_qty > 0
        else "Currently out of stock"
    )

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
        store_fulfilment=store_fulfilment,
        available_variants=available_variants,
        available_stock=avail_text[:80],
        return_policy_summary=return_policy_summary,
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
