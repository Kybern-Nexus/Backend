"""Atomic guest claim and cart ownership; claimed credentials cannot be reused."""

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from .models import IdentityCart
from .sessions import digest, utcnow, InvalidSession
from api.v1.app.user.models.anonymous_user import AnonymousSession


def cart_row(db, owner_id):
    db.execute(
        insert(IdentityCart)
        .values(owner_id=owner_id, items=[])
        .on_conflict_do_nothing()
    )
    return db.execute(
        select(IdentityCart).where(IdentityCart.owner_id == owner_id).with_for_update()
    ).scalar_one()


def claim(db, token, user_id):
    if not token:
        return
    guest = db.execute(
        select(AnonymousSession)
        .where(AnonymousSession.token_hash == digest(token))
        .with_for_update()
    ).scalar_one_or_none()
    if not guest or guest.expires_at <= utcnow() or guest.linked_user_id is not None:
        raise InvalidSession()
    # Login already locks the account; consistent guest then cart lock ordering.
    old = db.get(IdentityCart, guest.id)
    target = cart_row(db, user_id)
    items = list(target.items)
    for item in old.items if old else []:
        match = next(
            (
                x
                for x in items
                if x["product_id"] == item["product_id"]
                and x["store_id"] == item["store_id"]
            ),
            None,
        )
        if match:
            match["quantity"] += item["quantity"]
        else:
            items.append({**item, "user_id": str(user_id)})
    target.items = items
    if old:
        db.delete(old)
    from api.modules.commerce.service import merge_guest
    merge_guest(db, guest.id, user_id)
    guest.linked_user_id, guest.linked_at = user_id, utcnow()
    db.flush()
    from api.modules.conversations.participants import claim as claim_conversations
    claim_conversations(db, guest, user_id)



def claim_for_sign_in(db, token, user_id):
    """Expired/reused guest cookies cannot prevent legitimate sign-in.

    A nested transaction also prevents any late guest-claim failure from
    committing a partial cart/conversation ownership transfer.
    """
    try:
        with db.begin_nested():
            claim(db, token, user_id)
    except InvalidSession:
        return False
    return True
