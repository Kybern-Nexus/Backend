"""store resources."""

from typing import Optional
from fastapi import APIRouter, Depends, Query, status, Request, Response
from api.v1.app.store.managers.store_manager import StoreManager
from api.v1.app.store.schemas.requests.store import (
    StoreCreateRequest,
    StoreUpdateRequest,
)
from api.v1.utils.auth2 import is_merchant, oauth2_schema, User

from api.v1.database.db import get_db
from sqlalchemy.orm import Session

router = APIRouter(prefix="/api/v1/store", tags=["Store Management Endpoints"])


@router.post(
    "/create", status_code=status.HTTP_201_CREATED, summary="Create a new store"
)
def create_store(
    store_data: StoreCreateRequest,
    request: Request,
    current_user: User = Depends(oauth2_schema),
    db: Session = Depends(get_db),
):
    """create store endpoint."""
    is_merchant(request)
    manager = StoreManager(current_user)
    return manager.create_store(store_data, db)


@router.patch(
    "/update/{store_id}", status_code=status.HTTP_200_OK, summary="Update store data"
)
def update_store(
    store_id: str,
    update_data: StoreUpdateRequest,
    request: Request,
    current_user: User = Depends(oauth2_schema),
    db: Session = Depends(get_db),
):
    """update store endpoint."""
    is_merchant(request)
    manager = StoreManager(current_user)
    return manager.update_store(store_id, update_data, db)


@router.get("/store", status_code=status.HTTP_200_OK, summary="Get user store details")
def get_user_store(
    request: Request,
    current_user: User = Depends(oauth2_schema),
    db: Session = Depends(get_db),
):
    """get user store endpoint."""
    is_merchant(request)

    # Create an instance of StoreManager with the current user
    manager = StoreManager(current_user)

    # Fetch the store for the current user (either active or suspended)
    store = manager.get_store(db)

    return store


@router.delete(
    "/delete/{store_id}", status_code=status.HTTP_200_OK, summary="Delete a store"
)
def delete_store(
    store_id: str,
    request: Request,
    current_user: User = Depends(oauth2_schema),
    reason: Optional[str] = Query(
        None, description="Optional reason for deleting the store."
    ),
    db: Session = Depends(get_db),
):
    """
    Endpoint to soft delete a store by marking it as inactive, with an optional reason.
    """
    # Ensuring the current user is a merchant
    is_merchant(request)

    # Creating an instance of StoreManager with the current user
    manager = StoreManager(current_user)

    # Calling the delete_store method, passing the reason if provided
    return manager.delete_store(store_id, db, reason=reason)


# @router.put("suspend/{store_id}", status_code=status.HTTP_200_OK, summary="Suspend a store")
# async def suspend_store(
#         store_id: str,
#         request: Request,
#         current_user: User = Depends(oauth2_schema),
# ):
#     is_admin(request)
#     manager = StoreManager(current_user)
#     return manager.suspend_store(store_id)


@router.get("/public/{store_id}")
def public_identity(store_id: str, response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    from uuid import UUID
    from sqlalchemy import select
    from fastapi import HTTPException
    from api.v1.app.store.models.store_model import Store
    from api.v1.app.enums.enums import StoreStatus
    from api.v1.app.store.managers.store_manager import public_store, slugify_store_name

    store = None
    try:
        ident = UUID(store_id)
    except ValueError:
        ident = None

    if ident is not None:
        store = db.execute(
            select(Store).where(
                Store.id == ident,
                Store.deleted_at.is_(None),
                Store.store_status != StoreStatus.SUSPENDED,
            )
        ).scalar_one_or_none()
    else:
        target_slug = slugify_store_name(store_id)
        if target_slug:
            candidates = db.execute(
                select(Store).where(
                    Store.deleted_at.is_(None),
                    Store.store_status != StoreStatus.SUSPENDED,
                )
            ).scalars().all()
            store = next(
                (item for item in candidates if slugify_store_name(item.store_name) == target_slug),
                None,
            )
    if not store:
        raise HTTPException(404, "Store not found", headers={"Cache-Control": "no-store"})
    return public_store(store, db)
