from uuid import UUID
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from api.infrastructure.identity.http import current_user
from api.modules.conversations.guest_http import conversation_user
from api.modules.catalog.observability import observed
from api.v1.database.db import get_db
from .schemas import Evaluate
from .service import decide
from .models import DecisionRecord
from api.modules.conversations import service as conversations
from api.modules.conversations.models import NegotiationSession

router = APIRouter(
    prefix="/api/v1/conversations/negotiations", tags=["Marts decisions"]
)


@router.get("/{ident}/decisions/{decision_id}/audit")
def merchant_audit(
    ident: UUID,
    decision_id: UUID,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    neg = db.get(NegotiationSession, ident)
    if not neg:
        conversations.reject()
    _, store = conversations.access(db, user, neg.conversation_id)
    if user.id != store.owner_id:
        conversations.reject("Merchant access required", 403)
    row = db.get(DecisionRecord, decision_id)
    if not row or row.negotiation_id != ident:
        conversations.reject()
    return {"decision_id": str(row.id), "request": row.request, "audit": row.audit}


@router.post("/{ident}/evaluate")
@observed("negotiation.evaluate")
def evaluate(
    ident: UUID,
    body: Evaluate,
    user=Depends(conversation_user),
    db: Session = Depends(get_db),
):
    result = decide(db, user, ident, body)
    db.commit()
    return result
