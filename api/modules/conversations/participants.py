"""Stable encrypted-history identities with explicit guest-to-account ownership."""

from types import SimpleNamespace

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from api.infrastructure.jobs.models import utcnow
from api.v1.app.user.models.anonymous_user import AnonymousSession
from api.v1.app.user.models.user_model import User

from .models import (
    Conversation,
    ConversationClaim,
    ConversationParticipant,
    NegotiationSession,
)


def account_id(db, ident):
    row = db.get(ConversationParticipant, ident)
    return row.user_id if row else None


def buyer(db, conv, user):
    from api.v1.app.store.models.store_model import Store

    store = db.get(Store, conv.store_id)
    if store and (account_id(db, conv.buyer_id) or conv.buyer_id) == store.owner_id:
        return False
    return user.id == conv.buyer_id or account_id(db, conv.buyer_id) == user.id


def identities(db, user_id):
    return select(ConversationParticipant.id).where(
        (ConversationParticipant.id == user_id)
        | (ConversationParticipant.user_id == user_id)
    )


def group(db, conv):
    owner = account_id(db, conv.buyer_id)
    return select(Conversation.id).where(
        Conversation.store_id == conv.store_id,
        Conversation.buyer_id.in_(identities(db, owner))
        if owner
        else Conversation.id == conv.id,
    )


def contains(db, conv, ident):
    return db.scalar(group(db, conv).where(Conversation.id == ident)) is not None


def lock(db, conv):
    # One stable account/guest mutex serializes writes across claimed threads,
    # without materializing/locking an unbounded list of historical aliases.
    account = account_id(db, conv.buyer_id)
    owner = account or conv.buyer_id
    if account:
        # Login/claim and reservation acceptance already lock the account first.
        # Preserve that order before acquiring the conversation-owner mutex.
        db.scalar(select(User.id).where(User.id == account).with_for_update(read=True))
    db.scalar(
        select(ConversationParticipant.id)
        .where(ConversationParticipant.id == owner)
        .with_for_update()
    )


def version(db, conv):
    return int(
        db.scalar(
            select(func.coalesce(func.sum(Conversation.message_version), 0)).where(
                Conversation.id.in_(group(db, conv))
            )
        )
    )


def ensure_guest(db, guest):
    db.execute(
        insert(ConversationParticipant)
        .values(id=guest.id, guest_id=guest.id)
        .on_conflict_do_nothing()
    )
    row = db.get(ConversationParticipant, guest.id, populate_existing=True)
    if row.guest_id != guest.id or row.user_id is not None:
        from api.infrastructure.identity.guest_browser import unavailable

        raise unavailable()
    return SimpleNamespace(id=guest.id, is_guest=True)


def active(db, ident):
    """Job/browser authority is re-read; a claimed cookie itself is never accepted."""
    row = db.get(ConversationParticipant, ident, populate_existing=True)
    if not row:
        return False
    if row.user_id:
        user = db.scalar(
            select(User)
            .where(User.id == row.user_id)
            .with_for_update(read=True)
            .execution_options(populate_existing=True)
        )
        return bool(
            user and user.is_active and user.email_verified and not user.deleted_at
        )
    guest = db.scalar(
        select(AnonymousSession)
        .where(AnonymousSession.id == row.guest_id)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    return bool(guest and not guest.linked_user_id and guest.expires_at > utcnow())


def claim(db, guest, user_id):
    """Called only inside the existing verified login/OAuth guest-cookie claim."""
    row = db.get(ConversationParticipant, guest.id)
    if not row:
        return
    if row.user_id is not None:
        raise ValueError("Conversation guest already claimed")
    db.scalar(
        select(ConversationParticipant.id)
        .where(ConversationParticipant.id == user_id)
        .with_for_update()
    )
    db.add(
        ConversationClaim(
            participant_id=row.id, user_id=user_id, claimed_at=guest.linked_at
        )
    )
    db.flush()
    row.user_id = user_id
    db.flush()
    # Fence every prepared summary/in-flight model result, not the immutable offer.
    from api.v1.app.store.models.store_model import Store

    from .service import bump, timer

    convs = list(
        db.scalars(
            select(Conversation)
            .where(Conversation.buyer_id == row.id)
            .order_by(Conversation.id)
            .with_for_update()
        )
    )
    for conv in convs:
        conv.message_version += 1
        store = db.get(Store, conv.store_id)
        for neg in db.scalars(
            select(NegotiationSession)
            .where(
                NegotiationSession.conversation_id == conv.id,
                NegotiationSession.state == "open",
            )
            .order_by(NegotiationSession.id)
            .with_for_update()
        ):
            if store.owner_id == user_id:
                neg.state = "closed"
            bump(neg)
            timer(db, neg, store, utcnow())
