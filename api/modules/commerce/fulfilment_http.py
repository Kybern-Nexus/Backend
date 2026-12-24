from uuid import UUID
from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session
from api.v1.database.db import get_db
from api.infrastructure.identity.http import current_user, PRIVATE
from api.modules.catalog.observability import observed
from . import fulfilment, fulfilment_schemas

router = APIRouter(prefix="/api/v1/commerce/fulfilment", tags=["Fulfilment"])


@router.get("/merchant")
def read_merchant(
    response: Response, user=Depends(current_user), db: Session = Depends(get_db)
):
    response.headers.update(PRIVATE)
    return fulfilment.read_merchant(db, user)


@router.put("/merchant")
@observed("fulfilment.write")
def update_merchant(
    body: fulfilment_schemas.Update,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db),
):
    result = fulfilment.update(db, user, body)
    db.commit()
    response.headers.update(PRIVATE)
    return result


@router.get("/saved-address")
def read_saved_address(
    response: Response, user=Depends(current_user), db: Session = Depends(get_db)
):
    response.headers.update(PRIVATE)
    return fulfilment.saved_address(db, user)


@router.put("/saved-address")
def write_saved_address(
    body: fulfilment_schemas.Address,
    response: Response,
    user=Depends(current_user),
):
    response.headers.update(PRIVATE)
    return fulfilment.save_address(user, body)


@router.get("/stores/{store_id}")
def store_options(store_id: UUID, response: Response, db: Session = Depends(get_db)):
    response.headers.update(PRIVATE)
    return fulfilment.public(db, store_id)
