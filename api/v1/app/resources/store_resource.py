from fastapi import APIRouter, Depends, status, Request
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
):
    is_merchant(request)
    manager = StoreManagement(current_user)
    return manager.list_stores()


@router.delete("/delete/{store_id}", status_code=status.HTTP_200_OK, summary="Delete a store")
async def delete_store(
        store_id: str,
        request: Request,
        current_user: User = Depends(oauth2_schema),

):
    is_merchant(request)
    manager = StoreManagement(current_user)
    return manager.delete_store(store_id)


@router.put("suspend/{store_id}", status_code=status.HTTP_200_OK, summary="Suspend a store")
async def suspend_store(
        store_id: str,
        request: Request,
        current_user: User = Depends(oauth2_schema),
):
    is_admin(request)
    manager = StoreManagement(current_user)
    return manager.suspend_store(store_id)
