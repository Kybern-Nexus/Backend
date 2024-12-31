from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session
from ..managers.store_manager import StoreManagement
from ..schemas.requests.store import StoreCreateRequest, StoreUpdateRequest
from ...utils.auth import get_current_user, User
from ...utils.rbac import is_merchant
from ...database.db import get_db

router = APIRouter(prefix="/api", tags=["Store Management Endpoints"])

@router.post("/store/create", status_code=status.HTTP_201_CREATED, summary="Create new store")
async def create_store(
    store_data: StoreCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Endpoint to create a store.
    """
    manager = StoreManagement(db, current_user)
    return manager.create_store(store_data)

@router.put("/store/update/{store_id}", status_code=status.HTTP_200_OK, summary="Update store data")
async def update_store(
    store_id: str,
    update_data: StoreUpdateRequest,
    current_user: User = Depends(is_merchant),
    db: Session = Depends(get_db),
):
    """
    Endpoint to update a store.
    """
    manager = StoreManagement(db, current_user)
    return manager.update_store(store_id, update_data)

@router.get("/store/list", status_code=status.HTTP_200_OK, summary="Get store details")
async def list_stores(
    current_user: User = Depends(is_merchant),
    db: Session = Depends(get_db),
):
    """
    Endpoint to list all stores for the current user.
    """
    manager = StoreManagement(db, current_user)
    return manager.list_stores()

@router.delete("/store/delete/{store_id}", status_code=status.HTTP_200_OK, summary="Delete a store")
async def delete_store(
    store_id: str,
    current_user: User = Depends(is_merchant),
    db: Session = Depends(get_db),
):
    """
    Endpoint to delete a store.
    """
    manager = StoreManagement(db, current_user)
    return manager.delete_store(store_id)
