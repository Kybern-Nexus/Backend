from sqlalchemy.orm import Session
from fastapi import HTTPException, status
from ..schemas.requests.store import StoreCreateRequest, StoreUpdateRequest, StoreStatusEnum
from ..models.store import Store
from ...utils.auth import User
from ...utils.logging import log_audit_event, log_application_event

class StoreManagement:
    def __init__(self, db: Session, current_user: User):
        self.db = db
        self.current_user = current_user

    def create_store(self, store_data: StoreCreateRequest):
        """
        Handles the creation of a store.
        """
        log_application_event(
            user_id=self.current_user.id,
            event="Attempting to create a store",
            data=store_data.model_dump()
        )

        if self.db.query(Store).filter_by(store_name=store_data.store_name).first():
            log_audit_event(
                user_id=self.current_user.id,
                action="create_store",
                status="failure",
                reason="Store with the same name exists"
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="A store with this name already exists."
            )

        store = Store(
            store_name=store_data.store_name,
            description=store_data.description,
            logo_url=store_data.logo_url,
            store_status=store_data.store_status,
            owner_id=self.current_user.id
        )

        self.db.add(store)
        self.db.commit()
        self.db.refresh(store)

        log_audit_event(
            user_id=self.current_user.id,
            action="create_store",
            status="success",
            data=store_data.model_dump()
        )

        return store

    def update_store(self, store_id: str, update_data: StoreUpdateRequest):
        """
        Handles updating a store's information.
        """
        log_application_event(
            user_id=self.current_user.id,
            event="Attempting to update store",
            data={"store_id": store_id, **update_data.model_dump(exclude_unset=True)}
        )

        store = self.db.query(Store).filter_by(id=store_id, owner_id=self.current_user.id).first()
        if not store:
            log_audit_event(
                user_id=self.current_user.id,
                action="update_store",
                status="failure",
                reason="Store not found or unauthorized"
            )
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Store not found or you are not authorized to update it."
            )

        for key, value in update_data.model_dump(exclude_unset=True).items():
            setattr(store, key, value)

        self.db.commit()
        self.db.refresh(store)

        log_audit_event(
            user_id=self.current_user.id,
            action="update_store",
            status="success",
            data=update_data.model_dump(exclude_unset=True)
        )

        return store
    
    def list_stores(self):
        """
        Fetch all stores owned by the current user.
        """
        log_application_event(
            user_id=self.current_user.id,
            event="Fetching all stores",
        )

        stores = self.db.query(Store).filter_by(owner_id=self.current_user.id).all()

        if not stores:
            log_audit_event(
                user_id=self.current_user.id,
                action="list_stores",
                status="failure",
                reason="No stores found"
            )
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No stores found for the current user."
            )

        return stores

    def delete_store(self, store_id: str):
        """
        Soft delete a store by changing its status.
        """
        log_application_event(
            user_id=self.current_user.id,
            event="Attempting to delete store",
            data={"store_id": store_id}
        )

        store = self.db.query(Store).filter_by(id=store_id, owner_id=self.current_user.id).first()
        if not store:
            log_audit_event(
                user_id=self.current_user.id,
                action="delete_store",
                status="failure",
                reason="Store not found or unauthorized"
            )
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Store not found or you are not authorized to delete it."
            )

        store.store_status = StoreStatusEnum.inactive
        self.db.commit()

        log_audit_event(
            user_id=self.current_user.id,
            action="delete_store",
            status="success",
            data={"store_id": store_id}
        )

        return {"message": "Store deleted successfully."}