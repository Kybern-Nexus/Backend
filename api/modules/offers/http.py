from uuid import UUID
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from api.infrastructure.identity.http import current_user
from api.modules.conversations.guest_http import conversation_user
from api.v1.database.db import get_db
from api.modules.catalog.observability import observed
from . import service, schemas

router = APIRouter(
    prefix="/api/v1/conversations", tags=["Versioned offers and deal summaries"]
)


@router.get("/negotiations/{ident}/offers")
def listing(
    ident: UUID,
    page: int = Query(1, ge=1, le=10000),
    user=Depends(conversation_user),
    db: Session = Depends(get_db),
):
    return service.listing(db, user, ident, page=page)


@router.post("/negotiations/{ident}/offers", status_code=201)
@observed("offer.issue")
def issue(
    ident: UUID,
    body: schemas.Issue,
    user=Depends(conversation_user),
    db: Session = Depends(get_db),
):
    result = service.issue(db, user, ident, body)
    db.commit()
    from api.modules.conversations.realtime import publish_sync

    if isinstance(result, dict) and result.get("conversation_id"):
        publish_sync(result["conversation_id"], "thread.updated")
    return result


@router.post("/offers/{ident}/summary")
@observed("offer.summary")
def summary(ident: UUID, user=Depends(current_user), db: Session = Depends(get_db)):
    return service.summary(db, user, ident)


@router.post("/offers/{ident}/accept")
@observed("offer.accept")
def accept(
    ident: UUID,
    body: schemas.Accept,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    result = service.accept(db, user, ident, body)
    db.commit()
    from api.modules.conversations.realtime import publish_sync

    if isinstance(result, dict) and result.get("conversation_id"):
        publish_sync(result["conversation_id"], "thread.updated")
    return result
