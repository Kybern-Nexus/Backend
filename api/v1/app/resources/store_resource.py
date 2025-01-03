from fastapi import APIRouter, Depends, status
from ..managers.store_manager import StoreManagement
from ..schemas.requests.store import StoreCreateRequest, StoreUpdateRequest
from ...utils.auth import User
# from ...utils.rbac import is_merchant
from ...utils.auth2 import is_merchant, oauth2_schema, is_admin, is_buyer

router = APIRouter(prefix="/api", tags=["Store Management Endpoints"])


@router.post("/store/create", status_code=status.HTTP_201_CREATED, summary="Create new store", )
async def create_store(
        store_data: StoreCreateRequest,
        current_user=Depends(oauth2_schema),
        # role=Depends(is_merchant)
):
    manager = StoreManagement(current_user)
    return await manager.create_store(store_data)


@router.put("/store/update/{store_id}", status_code=status.HTTP_200_OK, summary="Update store data")
async def update_store(
        store_id: str,
        update_data: StoreUpdateRequest,
        current_user: User = Depends(is_merchant),
):
    manager = StoreManagement(current_user)
    return await manager.update_store(store_id, update_data)


@router.get("/store/list", status_code=status.HTTP_200_OK, summary="Get store details")
async def list_stores(current_user: User = Depends(is_merchant)):
    manager = StoreManagement(current_user)
    return await manager.list_stores()


@router.delete("/store/delete/{store_id}", status_code=status.HTTP_200_OK, summary="Delete a store")
async def delete_store(
        store_id: str,
        current_user: User = Depends(is_merchant),
):
    manager = StoreManagement(current_user)
    return await manager.delete_store(store_id)
