"""Cookie-only user/guest cart ownership; no caller-supplied owner/store/prices."""

from uuid import UUID
from fastapi import APIRouter, Depends, Request, Response, HTTPException, Query
from starlette.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.orm import Session
from api.v1.database.db import get_db
from api.infrastructure.identity.http import current_user, check_csrf, PRIVATE
from api.infrastructure.identity.sessions import cookie_names, digest
from api.infrastructure.jobs.models import utcnow
from api.v1.utils.config import settings
from api.v1.app.user.models.anonymous_user import AnonymousSession, GUEST_COOKIE
from api.v1.app.user.models.user_model import User
from . import schemas, service, checkout
from api.modules.catalog.observability import observed

router = APIRouter(prefix="/api/v1/commerce/cart", tags=["Marketplace cart"])


def authenticated_owner(db, user_id):
    locked = db.scalar(
        select(User)
        .where(User.id == user_id)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    if (
        not locked
        or not locked.is_active
        or locked.deleted_at is not None
        or not locked.email_verified
    ):
        raise HTTPException(403, "Buyer account unavailable", headers=PRIVATE)
    return locked.id


def guest_owner(request, db):
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        check_csrf(request, db)
    token = request.cookies.get(GUEST_COOKIE)
    guest = (
        db.scalar(
            select(AnonymousSession)
            .where(AnonymousSession.token_hash == digest(token))
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if token
        else None
    )
    if not guest or guest.linked_user_id or guest.expires_at <= utcnow():
        raise HTTPException(
            401, "A valid buyer or guest session is required", headers=PRIVATE
        )
    return guest.id


async def owner(request: Request, db: Session = Depends(get_db)):
    # Ownership locks can wait behind another request. Keep that wait off the
    # event loop so its response/session cleanup can release the earlier lock.
    # Each request uses its SQLAlchemy session sequentially, never concurrently.
    names = cookie_names(settings)
    if request.cookies.get(names["access"]) or request.cookies.get(names["refresh"]):
        user = await current_user(request, db)
        return await run_in_threadpool(authenticated_owner, db, user.id)
    return await run_in_threadpool(guest_owner, request, db)


@router.get("")
def read_cart(response: Response, ident=Depends(owner), db: Session = Depends(get_db)):
    response.headers.update(PRIVATE)
    return service.view(db, ident)


@router.put("/items")
@observed("cart.write")
def put_item(
    body: schemas.PutItem,
    response: Response,
    ident=Depends(owner),
    db: Session = Depends(get_db),
):
    result = service.put_item(db, ident, body)
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.delete("/items/{key}")
@observed("cart.write")
def remove_item(
    key: UUID,
    response: Response,
    expected_revision: int = Query(ge=0),
    ident=Depends(owner),
    db: Session = Depends(get_db),
):
    result = service.remove_item(db, ident, key, expected_revision)
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.post("/agreements/{agreement_id}")
@observed("cart.write")
def add_agreement(
    agreement_id: UUID,
    body: schemas.AddAgreement,
    response: Response,
    ident=Depends(owner),
    db: Session = Depends(get_db),
):
    result = service.add_agreement(db, ident, agreement_id, body.expected_revision)
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.post("/checkouts", status_code=201)
@observed("checkout.review")
def prepare_checkout(
    body: schemas.PrepareCheckout,
    response: Response,
    ident=Depends(owner),
    db: Session = Depends(get_db),
):
    result = checkout.prepare(db, ident, body)
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.get("/checkouts/{review_id}")
def read_checkout(
    review_id: UUID,
    response: Response,
    ident=Depends(owner),
    db: Session = Depends(get_db),
):
    response.headers.update(PRIVATE)
    return checkout.read(db, ident, review_id)


@router.post("/checkouts/{review_id}/validate")
@observed("checkout.review")
def validate_checkout(
    review_id: UUID,
    response: Response,
    ident=Depends(owner),
    db: Session = Depends(get_db),
):
    result = checkout.revalidate(db, ident, review_id)
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.post("/session")
async def cart_session(
    request: Request, response: Response, db: Session = Depends(get_db)
):
    from api.infrastructure.identity import guest_browser

    if guest_browser.authenticated_cookies(request):
        ident = await owner(request, db)
        is_guest = False
    else:
        ident = (await guest_browser.ensure(request, response, db)).id
        is_guest = True

    def read_and_commit():
        result = {**service.view(db, ident), "is_guest": is_guest}
        db.commit()
        return result

    result = await run_in_threadpool(read_and_commit)
    response.headers.update(PRIVATE)
    return result


@router.post("/session/reset")
def reset_cart_session(
    request: Request, response: Response, db: Session = Depends(get_db)
):
    from api.infrastructure.identity import guest_browser

    result = guest_browser.reset(request, response, db)
    db.commit()
    return result
