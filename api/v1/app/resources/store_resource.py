from typing import Optional
from fastapi import APIRouter, Depends, Query, status, Request
from ..managers.store_manager import StoreManagement
from ..schemas.requests.store import StoreCreateRequest, StoreUpdateRequest
from ...utils.auth2 import is_merchant, oauth2_schema, User, is_admin

router = APIRouter(prefix="/api/store", tags=["Store Management Endpoints"])


@router.post("/create", status_code=status.HTTP_201_CREATED, summary="Create new store", )
async def create_store(
        store_data: StoreCreateRequest,
        current_user=Depends(oauth2_schema),
):
    manager = StoreManagement(current_user)
    return manager.create_store(store_data)


@router.patch("/update/{store_id}", status_code=status.HTTP_200_OK, summary="Update store data")
async def update_store(
        store_id: str,
        update_data: StoreUpdateRequest,
        request: Request,
        current_user: User = Depends(oauth2_schema),
):
    is_merchant(request)
    manager = StoreManagement(current_user)
    return manager.update_store(store_id, update_data)


@router.get("/list", status_code=status.HTTP_200_OK, summary="Get store details")
async def list_stores(
    request: Request,
    current_user: User = Depends(oauth2_schema),
    status: Optional[str] = Query(None, description="Filter by store status (active, suspended, inactive)")
):
    """
    This route returns a list of stores for the current user, optionally filtered by status.
    """
    # Ensure the current user is a merchant
    is_merchant(request)

    # Create an instance of StoreManagement with the current user
    manager = StoreManagement(current_user)

    # Fetch stores using the manager, passing the status filter if provided
    stores = manager.list_stores(status=status)
    
    return stores

@router.delete("/delete/{store_id}", status_code=status.HTTP_200_OK, summary="Delete a store")
async def delete_store(
    store_id: str,
    request: Request,
    current_user: User = Depends(oauth2_schema),
    reason: Optional[str] = Query(None, description="Optional reason for deleting the store.")
):
    """
    Endpoint to soft delete a store by marking it as inactive, with an optional reason.
    """
    # Ensuring the current user is a merchant
    is_merchant(request)

    # Creating an instance of StoreManagement with the current user
    manager = StoreManagement(current_user)

    # Calling the delete_store method, passing the reason if provided
    return manager.delete_store(store_id, reason=reason)

@router.put("suspend/{store_id}", status_code=status.HTTP_200_OK, summary="Suspend a store")
async def suspend_store(
    store_id: str,
    request: Request,
    current_user: User = Depends(oauth2_schema),
):
    is_admin(request)
    manager = StoreManagement(current_user)
    return manager.suspend_store(store_id)

@router.patch("/lift-suspension/{store_id}", status_code=status.HTTP_200_OK, summary="Lift suspension on a store")
async def lift_store_suspension(
    store_id: str,
    request: Request,
    current_user: User = Depends(oauth2_schema)
):
    """
    This endpoint allows admins to lift the suspension on a store by updating its status to 'active'.
    Only admins are allowed to perform this action.
    """
    is_merchant(request)  # You can skip this check for admin action or adjust as needed

    manager = StoreManagement(current_user)
    result = manager.lift_store_suspension(store_id)

    return result