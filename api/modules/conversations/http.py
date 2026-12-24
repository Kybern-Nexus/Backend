"""Same-origin cookie/CSRF transport with explicit participant projections."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from api.infrastructure.identity.http import current_user
from api.infrastructure.identity.limiting import EndpointRateLimit
from api.modules.catalog.observability import observed
from api.modules.catalog.service import owned_store
from api.modules.media.service import trusted_logo
from api.v1.app.store.models.store_model import Store
from api.v1.database.db import get_db

from . import participants, service
from .crypto import binding, open_text
from .guest_http import conversation_user
from .models import (
    ContextFact,
    Conversation,
    ConversationMessage,
    ConversationRead,
    NegotiationSession,
)
from .schemas import (
    Control,
    FactCreate,
    MessageCreate,
    PolicyWrite,
    RelationshipCreate,
    ReviewDecision,
    ReviewRequest,
    Start,
)

router = APIRouter(
    prefix="/api/v1/conversations", tags=["Store conversations and seller control"]
)


def relationship(row, db):
    from api.v1.app.user.models.user_model import User

    store = db.get(Store, row.store_id)
    buyer_account_id = participants.account_id(db, row.buyer_id)
    buyer = db.get(User, buyer_account_id) if buyer_account_id else None
    return {
        "id": str(row.id),
        "store_id": str(row.store_id),
        "buyer_id": str(row.buyer_id),
        "store_name": store.store_name if store else "Store unavailable",
        "store_logo_url": trusted_logo(db, store),
        "buyer_name": buyer.first_name
        if buyer and not buyer.deleted_at
        else "Customer",
        "created_at": row.created_at,
    }


@router.post("/guest-session")
async def guest_session(
    request: Request, response: Response, db: Session = Depends(get_db)
):
    from api.infrastructure.identity.guest_browser import ensure
    from api.infrastructure.identity.http import PRIVATE

    guest = await ensure(request, response, db)
    from starlette.concurrency import run_in_threadpool

    principal = await run_in_threadpool(participants.ensure_guest, db, guest)
    await run_in_threadpool(db.commit)
    response.headers.update(PRIVATE)
    return {"participant_id": str(principal.id), "is_guest": True}


@router.get("/policies")
def policy(
    product_id: UUID | None = None,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    store = owned_store(db, user)
    if product_id:
        from api.modules.catalog.models import CatalogProduct

        product = db.get(CatalogProduct, product_id)
        if not product or product.store_id != store.id:
            service.reject("Product not found")
    latest = service.latest(db, store.id, product_id)
    rules, token = service.effective(db, store.id, product_id)
    return {
        "version": latest.version if latest else 0,
        "rules": rules.model_dump(mode="json"),
        "policy_token": token,
        "uses_defaults": latest is None,
        "product_name": product.name if product_id else None,
        "product_base_unit": product.base_unit if product_id else None,
    }


@router.put("/policies")
@observed("conversation.write")
def write_policy(
    body: PolicyWrite, user=Depends(current_user), db: Session = Depends(get_db)
):
    row = service.write_policy(db, user, body)
    result = {"version": row.version, "rules": row.rules}
    db.commit()
    return result


def _mark_read(db: Session, conv: Conversation, user) -> int:
    if getattr(user, "is_guest", False) or not getattr(user, "id", None):
        return 0
    version = int(conv.message_version or 0)
    statement = insert(ConversationRead).values(
        conversation_id=conv.id, user_id=user.id, last_read_version=version
    )
    statement = statement.on_conflict_do_update(
        index_elements=[ConversationRead.conversation_id, ConversationRead.user_id],
        set_={
            "last_read_version": func.greatest(
                ConversationRead.last_read_version, statement.excluded.last_read_version
            ),
            "updated_at": func.now(),
        },
    ).returning(ConversationRead.last_read_version)
    return int(db.scalar(statement))


@router.get("")
def listing(
    page: int = Query(1, ge=1, le=10000),
    size: int = Query(20, ge=1, le=50),
    role: Literal["all", "buyer", "seller"] = Query("all"),
    user=Depends(conversation_user),
    db: Session = Depends(get_db),
):
    from .models import ConversationParticipant

    buyer_filter = Conversation.buyer_id.in_(participants.identities(db, user.id))
    seller_filter = Store.owner_id == user.id
    if role == "buyer":
        scope_filter = buyer_filter
    elif role == "seller":
        scope_filter = seller_filter
    else:
        scope_filter = or_(buyer_filter, seller_filter)

    ranked = (
        select(
            Conversation.id,
            func.row_number()
            .over(
                partition_by=(
                    Conversation.store_id,
                    func.coalesce(
                        ConversationParticipant.user_id, ConversationParticipant.id
                    ),
                ),
                order_by=(Conversation.created_at, Conversation.id),
            )
            .label("rank"),
        )
        .join(Store, Store.id == Conversation.store_id)
        .join(
            ConversationParticipant, ConversationParticipant.id == Conversation.buyer_id
        )
        .where(scope_filter)
        .subquery()
    )
    rows = list(
        db.scalars(
            select(Conversation)
            .join(ranked, ranked.c.id == Conversation.id)
            .where(ranked.c.rank == 1)
            .order_by(Conversation.created_at.desc(), Conversation.id)
            .offset((page - 1) * size)
            .limit(size)
        )
    )
    is_guest = bool(getattr(user, "is_guest", False))
    read_map: dict = {}
    unread_count = 0
    if not is_guest and getattr(user, "id", None):
        if rows:
            reads = db.scalars(
                select(ConversationRead).where(
                    ConversationRead.user_id == user.id,
                    ConversationRead.conversation_id.in_([r.id for r in rows]),
                )
            )
            read_map = {r.conversation_id: int(r.last_read_version) for r in reads}
        unread_count = int(
            db.scalar(
                select(func.count(Conversation.id))
                .join(ranked, ranked.c.id == Conversation.id)
                .outerjoin(
                    ConversationRead,
                    (ConversationRead.conversation_id == Conversation.id)
                    & (ConversationRead.user_id == user.id),
                )
                .where(
                    ranked.c.rank == 1,
                    Conversation.message_version
                    > func.coalesce(ConversationRead.last_read_version, 0),
                )
            )
            or 0
        )

    latest_messages: dict = {}
    if rows:
        conv_ids = [r.id for r in rows]
        msg_ranked = (
            select(
                ConversationMessage.id,
                func.row_number()
                .over(
                    partition_by=ConversationMessage.conversation_id,
                    order_by=(
                        ConversationMessage.created_at.desc(),
                        ConversationMessage.id.desc(),
                    ),
                )
                .label("mrank"),
            )
            .where(ConversationMessage.conversation_id.in_(conv_ids))
            .subquery()
        )
        for msg in db.scalars(
            select(ConversationMessage)
            .join(msg_ranked, msg_ranked.c.id == ConversationMessage.id)
            .where(msg_ranked.c.mrank == 1)
        ):
            latest_messages[msg.conversation_id] = msg

    def _preview(conv, msg):
        if not msg:
            return None
        try:
            text = open_text(
                msg.ciphertext,
                binding(
                    conv,
                    msg.id,
                    "message:" + msg.author_kind + ":" + str(msg.negotiation_id or "-"),
                    msg.author_id,
                ),
            )
        except Exception:
            return None
        cleaned = " ".join((text or "").split())
        if len(cleaned) > 90:
            return cleaned[:87].rstrip() + "..."
        return cleaned or None

    items = []
    for r in rows:
        last_msg = latest_messages.get(r.id)
        unread_msgs = (
            max(0, int(r.message_version or 0) - read_map.get(r.id, 0))
            if not is_guest
            else 0
        )
        items.append(
            {
                **relationship(r, db),
                "message_version": int(r.message_version or 0),
                "unread": bool(unread_msgs > 0),
                "unread_messages_count": unread_msgs,
                "last_message_preview": _preview(r, last_msg),
                "last_message_at": last_msg.created_at if last_msg else r.created_at,
                "last_message_author": last_msg.author_kind if last_msg else None,
            }
        )
    return {
        "items": items,
        "page": page,
        "size": size,
        "unread_count": unread_count,
    }


@router.post("", status_code=201)
@observed("conversation.write")
def create(
    body: RelationshipCreate,
    user=Depends(conversation_user),
    db: Session = Depends(get_db),
):
    row = service.new_relationship(db, user, body.store_id)
    db.flush()
    result = relationship(row, db)
    db.commit()
    return result


@router.get("/{ident}")
def detail(
    ident: UUID,
    messages_page: int = Query(1, ge=1, le=10000),
    negotiations_page: int = Query(1, ge=1, le=10000),
    user=Depends(conversation_user),
    db: Session = Depends(get_db),
):
    conv, store = service.access(db, user, ident)
    conversation_ids = participants.group(db, conv)
    messages = list(
        db.scalars(
            select(ConversationMessage)
            .where(ConversationMessage.conversation_id.in_(conversation_ids))
            .order_by(
                ConversationMessage.created_at.desc(), ConversationMessage.id.desc()
            )
            .offset((messages_page - 1) * 50)
            .limit(50)
        )
    )
    negotiations = db.scalars(
        select(NegotiationSession)
        .where(NegotiationSession.conversation_id.in_(conversation_ids))
        .order_by(NegotiationSession.created_at.desc(), NegotiationSession.id)
        .offset((negotiations_page - 1) * 50)
        .limit(50)
    )
    from api.modules.dialogue.queue import enabled, public_turns

    assistant = public_turns(db, [m.id for m in messages])
    from api.modules.commerce.disputes import conversation_cases

    return {
        **relationship(conv, db),
        "canonical_id": str(
            db.scalar(
                select(Conversation.id)
                .where(Conversation.id.in_(conversation_ids))
                .order_by(Conversation.created_at, Conversation.id)
                .limit(1)
            )
        ),
        "viewer": "seller" if user.id == store.owner_id else "buyer",
        "is_guest": bool(getattr(user, "is_guest", False)),
        "store_name": store.store_name,
        "store_logo_url": trusted_logo(db, store),
        "store_availability": {
            "merchant_presence": store.merchant_presence,
            "accepting_orders": bool(service.active(store) and store.accepting_orders),
            "business_hours": store.business_hours,
        },
        "encrypted_with_authorized_store_assistant_access": True,
        "assistant": {"enabled": enabled()},
        "messages": [
            {
                **service.message_dict(db.get(Conversation, m.conversation_id), m),
                **assistant.get(str(m.id), {}),
            }
            for m in reversed(messages)
        ],
        "negotiations": [service.negotiation_dict(db, n, store) for n in negotiations],
        "messages_page": messages_page,
        "negotiations_page": negotiations_page,
        "item_disputes": conversation_cases(db, conv),
    }


chat_limit = EndpointRateLimit(per_ip=90, per_actor=45, scope="chat")


@router.post(
    "/{ident}/messages", status_code=201, dependencies=[Depends(chat_limit)]
)
@observed("conversation.write")
def message(
    ident: UUID,
    body: MessageCreate,
    user=Depends(conversation_user),
    db: Session = Depends(get_db),
):
    row = service.post_message(db, user, ident, body)
    conv, _ = service.access(db, user, row.conversation_id)
    _mark_read(db, conv, user)
    result = service.message_dict(conv, row)
    db.commit()
    from .realtime import publish_sync

    publish_sync(conv.id, "thread.updated")
    try:
        from api.modules.notifications.mobile_push import send_expo_push

        store = db.get(Store, conv.store_id)
        buyer_uid = participants.account_id(db, conv.buyer_id)
        if row.author == "buyer" and store and store.owner_id:
            send_expo_push(
                db,
                store.owner_id,
                title=f"New message for {store.store_name}",
                body=body.text[:140],
                data={"conversation_id": str(conv.id), "role": "seller"},
            )
        elif row.author == "seller" and buyer_uid:
            send_expo_push(
                db,
                buyer_uid,
                title=store.store_name if store else "Store reply",
                body=body.text[:140],
                data={"conversation_id": str(conv.id), "role": "buyer"},
            )
    except Exception:
        return result
    return result


@router.post("/{ident}/read")
def mark_read(
    ident: UUID,
    user=Depends(conversation_user),
    db: Session = Depends(get_db),
):
    conv, _ = service.access(db, user, ident)
    version = _mark_read(db, conv, user)
    db.commit()
    return {"conversation_id": str(conv.id), "last_read_version": version}


@router.post(
    "/{ident}/negotiations", status_code=201, dependencies=[Depends(chat_limit)]
)
@observed("conversation.write")
def start(
    ident: UUID,
    body: Start,
    user=Depends(conversation_user),
    db: Session = Depends(get_db),
):
    row = service.start(db, user, ident, body)
    _, store = service.access(db, user, ident)
    result = service.negotiation_dict(db, row, store)
    db.commit()
    return result


@router.post("/negotiations/{ident}/control")
@observed("conversation.control")
def control(
    ident: UUID,
    body: Control,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    row = service.control(db, user, ident, body)
    _, store = service.access(db, user, row.conversation_id)
    result = service.negotiation_dict(db, row, store)
    db.commit()
    from .realtime import publish_sync

    publish_sync(row.conversation_id, "thread.updated")
    return result


@router.post("/negotiations/{ident}/reviews", status_code=201)
@observed("conversation.control")
def review(
    ident: UUID,
    body: ReviewRequest,
    user=Depends(conversation_user),
    db: Session = Depends(get_db),
):
    row = service.request_review(db, user, ident, body)
    result = service.review_dict(row)
    db.commit()
    from .realtime import publish_sync

    publish_sync(row.conversation_id, "thread.updated")
    return result


@router.post("/reviews/{ident}/decision")
@observed("conversation.control")
def decide(
    ident: UUID,
    body: ReviewDecision,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    row = service.decide_review(db, user, ident, body)
    result = service.review_dict(row)
    db.commit()
    from .realtime import publish_sync

    publish_sync(row.conversation_id, "thread.updated")
    return result


@router.delete("/reviews/{ident}")
@observed("conversation.control")
def withdraw(
    ident: UUID,
    expected_epoch: int = Query(ge=1),
    user=Depends(conversation_user),
    db: Session = Depends(get_db),
):
    row = service.withdraw_review(db, user, ident, expected_epoch)
    result = service.review_dict(row)
    db.commit()
    return result


@router.post("/{ident}/facts", status_code=201)
def fact(
    ident: UUID,
    body: FactCreate,
    user=Depends(conversation_user),
    db: Session = Depends(get_db),
):
    row = service.fact(db, user, ident, body)
    db.commit()
    return {
        "id": str(row.id),
        "status": "unconfirmed",
        "source_message_id": str(row.source_message_id),
    }


@router.post("/facts/{ident}/confirm")
def confirm_fact(
    ident: UUID, user=Depends(conversation_user), db: Session = Depends(get_db)
):
    row = service.confirm_fact(db, user, ident)
    db.commit()
    return {
        "id": str(row.id),
        "status": "speaker_confirmed",
        "confers_pricing_authority": False,
    }


@router.get("/{ident}/facts")
def facts(
    ident: UUID,
    page: int = Query(1, ge=1, le=10000),
    user=Depends(conversation_user),
    db: Session = Depends(get_db),
):
    conv, _ = service.access(db, user, ident)
    rows = db.scalars(
        select(ContextFact)
        .where(ContextFact.conversation_id.in_(participants.group(db, conv)))
        .order_by(ContextFact.created_at.desc(), ContextFact.id)
        .offset((page - 1) * 50)
        .limit(50)
    )
    result = []
    for row in rows:
        source = db.get(ConversationMessage, row.source_message_id)
        result.append(
            {
                "id": str(row.id),
                "source_message_id": str(source.id),
                "kind": row.kind,
                "text": open_text(
                    row.ciphertext,
                    binding(
                        db.get(Conversation, row.conversation_id),
                        row.id,
                        "fact:" + str(source.id) + ":" + row.kind,
                        source.author_id,
                    ),
                ),
                "status": "speaker_confirmed" if row.confirmed_by else "unconfirmed",
                "confers_pricing_authority": False,
            }
        )
    return {"items": result, "page": page}
