"""store resources."""

from typing import Optional
from fastapi import APIRouter, Depends, Query, status, Request
from api.v1.app.store.managers.store_manager import StoreManager
from api.v1.app.store.schemas.requests.store import StoreCreateRequest, StoreUpdateRequest
from api.v1.utils.auth2 import is_merchant, oauth2_schema, User

router = APIRouter(prefix="/api/v1/store", tags=["Store Management Endpoints"])


@router.post("/create", status_code=status.HTTP_201_CREATED, summary="Create new store")
async def create_store(
    store_data: StoreCreateRequest,
    request: Request,  # Include request to access the user's role
    current_user=Depends(oauth2_schema),  # Get the current authenticated user
):
    """create store endpoint."""
    # Check if the user is a merchant
    is_merchant(request)  # This will raise 403 Forbidden if the user is not a merchant

    manager = StoreManager(current_user)
    return manager.create_store(store_data)


@router.patch(
    "/update/{store_id}", status_code=status.HTTP_200_OK, summary="Update store data"
)
async def update_store(
    store_id: str,
    update_data: StoreUpdateRequest,
    request: Request,
    current_user: User = Depends(oauth2_schema),
):
    """update store endpoint."""
    is_merchant(request)
    manager = StoreManager(current_user)
    return manager.update_store(store_id, update_data)


@router.get("/store", status_code=status.HTTP_200_OK, summary="Get user store details")
async def get_user_store(request: Request, current_user: User = Depends(oauth2_schema)):
    """get user store endpoint."""
    is_merchant(request)

    # Create an instance of StoreManager with the current user
    manager = StoreManager(current_user)

    # Fetch the store for the current user (either active or suspended)
    store = manager.get_store()

    return store


@router.delete(
    "/delete/{store_id}", status_code=status.HTTP_200_OK, summary="Delete a store"
)
async def delete_store(
    store_id: str,
    request: Request,
    current_user: User = Depends(oauth2_schema),
    reason: Optional[str] = Query(
        None, description="Optional reason for deleting the store."
    ),
):
    """
    Endpoint to soft delete a store by marking it as inactive, with an optional reason.
    """
    # Ensuring the current user is a merchant
    is_merchant(request)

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
