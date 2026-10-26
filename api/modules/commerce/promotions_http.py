from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session
from api.v1.database.db import get_db
from api.infrastructure.identity.http import current_user, check_csrf, PRIVATE
from api.modules.catalog.observability import observed
from . import promotions
from .promotion_schemas import UpdatePromotion

router = APIRouter(
    prefix="/api/v1/commerce/promotions/merchant", tags=["Merchant promotions"]
)


@router.get("")
def read(response: Response, user=Depends(current_user), db: Session = Depends(get_db)):
    response.headers.update(PRIVATE)
    return promotions.read(db, user)


@router.put("")
@observed("commerce.promotion.write")
def update(
    body: UpdatePromotion,
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    check_csrf(request, db)
    result = promotions.update(db, user, body)
    db.commit()
    response.headers.update(PRIVATE)
    return result
