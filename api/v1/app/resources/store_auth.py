from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from uuid import UUID
from ..models.user_model import User, RoleType
from ..schemas.requests.store import StoreCreateRequest, StoreUpdateRequest
from ..schemas.responses.store import StoreResponse
from ..models.store import Store
from ...database.db import get_db
from .dependencies import get_current_user

router = APIRouter()

# Role-based access control utility
def role_required(required_roles: list[RoleType]):
    def role_checker(current_user: User = Depends(get_current_user)):
        if current_user.role not in required_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have the required permissions."
            )
        return current_user
    return role_checker

@router.post("/api/store/create", response_model=StoreResponse, status_code=status.HTTP_201_CREATED)
def create_store(
    store_data: StoreCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(role_required([RoleType.admin, RoleType.merchant]))
):
    # Check for duplicate store name
    existing_store = db.query(Store).filter(Store.store_name == store_data.store_name).first()
    if existing_store:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Store name already exists."
        )
    
    # Create a new store
    new_store = Store(
        store_name=store_data.store_name,
        description=store_data.description,
        logo_url=store_data.logo_url,
        owner_id=current_user.id,  # Accessing user ID from the current user object
        store_status=store_data.store_status
    )
    db.add(new_store)
    db.commit()
    db.refresh(new_store)
    return new_store

@router.put("/api/store/update/{store_id}", response_model=StoreResponse, status_code=status.HTTP_200_OK)
def update_store(
    store_id: UUID, 
    store_data: StoreUpdateRequest, 
    db: Session = Depends(get_db), 
    current_user: User = Depends(role_required([RoleType.admin, RoleType.merchant]))
):
    # Retrieve the store from the DB
    store = db.query(Store).filter(Store.id == store_id).first()
    
    if not store:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Store not found")

    # Check if the user is the owner or an admin
    if store.owner_id != current_user.id and current_user.role != RoleType.admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You are not authorized to update this store")

    # Update store fields
    if store_data.store_name:
        # Check for duplicate name
        existing_store = db.query(Store).filter(Store.store_name == store_data.store_name, Store.id != store_id).first()
        if existing_store:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Store name already exists."
            )
        store.store_name = store_data.store_name
    if store_data.description:
        store.description = store_data.description
    if store_data.logo_url:
        store.logo_url = store_data.logo_url
    if store_data.store_status:
        store.store_status = store_data.store_status

    # Commit the changes to the DB
    db.commit()
    db.refresh(store)

    return store
