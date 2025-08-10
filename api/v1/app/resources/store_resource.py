from typing import Optional
from fastapi import APIRouter, Depends, Query, status, Request
from ..managers.store_manager import StoreManager
from ..schemas.requests.store import StoreCreateRequest, StoreUpdateRequest
from ...utils.auth2 import is_merchant, oauth2_schema, User, is_admin

router = APIRouter(prefix="/api/v1/store", tags=["Store Management Endpoints"])


@router.post("/create", status_code=status.HTTP_201_CREATED, summary="Create new store")
async def create_store(
    store_data: StoreCreateRequest,
    current_user: User = Depends(oauth2_schema),
    _=Depends(is_merchant),
):
    manager = StoreManager(current_user)
    return manager.create_store(store_data)


@router.patch("/update/{store_id}", status_code=status.HTTP_200_OK, summary="Update store data")
async def update_store(
        store_id: str,
        update_data: StoreUpdateRequest,
        request: Request,
        current_user: User = Depends(oauth2_schema),
):
    is_merchant(request)
    manager = StoreManager(current_user)
    return manager.update_store(store_id, update_data)


@router.get("/store", status_code=status.HTTP_200_OK, summary="Get user store details")
async def get_user_store(
    request: Request,
    current_user: User = Depends(oauth2_schema)
):
    is_merchant(request)

    # Create an instance of StoreManager with the current user
    manager = StoreManager(current_user)

    # Fetch the store for the current user (either active or suspended)
    store = manager.get_store()

    return store


@router.delete(
    "/delete/{store_id}",
    status_code=status.HTTP_200_OK,
    summary="Soft delete a store",
    description="Soft deletes a store by marking its status as 'INACTIVE'. Only the store owner can delete their store."
)
async def delete_store(
    store_id: str,
    current_user: User = Depends(oauth2_schema),
    reason: Optional[str] = Query(None, description="Optional reason for deleting the store."),
    _=Depends(is_merchant),
):
    """
    Endpoint to soft delete a store by marking it as inactive, with an optional reason.
    """
    # Creating an instance of StoreManager with the current user
    manager = StoreManager(current_user)

    # Calling the delete_store method, passing the reason if provided
    return manager.delete_store(store_id, reason=reason)


# @router.put("suspend/{store_id}", status_code=status.HTTP_200_OK, summary="Suspend a store")
# async def suspend_store(
#         store_id: str,
#         request: Request,
#         current_user: User = Depends(oauth2_schema),
# ):
#     is_admin(request)
#     manager = StoreManager(current_user)
#     return manager.suspend_store(store_id)

