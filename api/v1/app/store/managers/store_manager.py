"""Store managers."""

import uuid
import logging
from typing import Optional
from fastapi import HTTPException, status
from sqlalchemy.orm import Session
from api.v1.app.store.schemas.requests.store import StoreCreateRequest, StoreUpdateRequest
from api.v1.utils.auth2 import User
from api.v1.utils.logging import log_audit_event, log_application_event
from api.v1.utils.decorators import service_handler
from api.v1.app.store.models.store_model import Store
from api.v1.app.enums.enums import StoreStatus
import logging
from datetime import datetime

logger = logging.getLogger(__name__)


class StoreManager:
    """store manager."""

    def __init__(self, current_user: User):
        self.current_user = current_user
        logger.info(f"StoreManager initialized for user {self.current_user.id}")

    @service_handler("Create store")
    def create_store(self, store_data: StoreCreateRequest, db: Session):
        """create store method."""
        log_application_event(
            user_id=self.current_user.id,
            event="Attempting to create a store",
            data=store_data.model_dump(),
        )

        existing_store = (
            db.query(Store)
            .filter(
                Store.owner_id == self.current_user.id,
                Store.store_status.in_([StoreStatus.ACTIVE, StoreStatus.SUSPENDED]),
            )
            .first()
        )

        if existing_store:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="You already have an active store",
            )

        inactive_store = (
            db.query(Store)
            .filter(
                Store.owner_id == self.current_user.id,
                Store.store_status == StoreStatus.INACTIVE,
            )
            .first()
        )

        if inactive_store:
            log_application_event(
                user_id=self.current_user.id,
                event="Creating a new store after previous store was marked inactive",
                data={"store_name": store_data.store_name},
            )

        name_check = db.query(Store).filter(Store.store_name == store_data.store_name).first()
        if name_check:
            log_audit_event(
                user_id=self.current_user.id,
                action="create_store",
                status="failure",
                reason="Store with the same name exists",
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="A store with this name already exists.",
            )

        try:
            new_store = Store(
                store_name=store_data.store_name,
                description=store_data.description,
                logo_url=str(store_data.logo_url) if store_data.logo_url else None,
                location=store_data.location,
                address=store_data.location, # Mapping location to address as per model
                store_status=store_data.store_status,
                owner_id=self.current_user.id,
            )
            db.add(new_store)
            db.commit()
            db.refresh(new_store)
            
            # Update user role to MERCHANT
            from api.v1.app.enums.enums import RoleType
            self.current_user.role = RoleType.MERCHANT
            db.add(self.current_user)
            db.commit()
            db.refresh(self.current_user)
        except Exception as e:
            logger.error(f"Error creating store: {str(e)}")
            log_audit_event(
                user_id=self.current_user.id,
                action="create_store",
                status="failure",
                reason="Failed to create store",
            )
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to create store.",
            )

        log_audit_event(
            user_id=self.current_user.id,
            action="create_store",
            status="success",
            data={"store_id": str(new_store.id), "store_name": new_store.store_name},
        )

        return {"message": "Store created successfully.", "data": new_store}

    @service_handler("Update store")
    def update_store(self, store_id: str, update_data: StoreUpdateRequest, db: Session):
        """update store method."""
        log_application_event(
            user_id=self.current_user.id,
            event="Attempting to update store",
            data={"store_id": store_id, **update_data.model_dump(exclude_unset=True)},
        )

        store = (
            db.query(Store)
            .filter(Store.id == store_id, Store.owner_id == self.current_user.id)
            .first()
        )

        if not store:
            log_audit_event(
                user_id=self.current_user.id,
                action="update_store",
                status="failure",
                reason="Store not found or unauthorized",
            )
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Store not found or you are not authorized to update it.",
            )

        try:
            update_payload = update_data.model_dump(exclude_unset=True)
            for key, value in update_payload.items():
                if key == "logo_url":
                    setattr(store, key, str(value))
                elif key == "store_status":
                     setattr(store, key, value)
                else:
                    setattr(store, key, value)
            
            db.commit()
            db.refresh(store)
        except Exception as e:
            logger.error(f"Error updating store: {str(e)}")
            log_audit_event(
                user_id=self.current_user.id,
                action="update_store",
                status="failure",
                reason="Failed to update store",
            )
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to update store.",
            )

        log_audit_event(
            user_id=self.current_user.id,
            action="update_store",
            status="success",
            data=update_payload,
        )

        return {"message": "Store updated successfully.", "data": store}

    @service_handler("Get store")
    def get_store(self, db: Session):
        """get store method."""
        log_application_event(
            user_id=self.current_user.id,
            event="Fetching store owned by the user",
            data={"user_id": self.current_user.id},
        )

        store = (
            db.query(Store)
            .filter(
                Store.owner_id == self.current_user.id,
                Store.store_status.in_([StoreStatus.ACTIVE, StoreStatus.SUSPENDED]),
            )
            .first()
        )

        if not store:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Store not found"
            )

        return {"message": "Store fetched successfully.", "data": store}

    @service_handler("Delete store")
    def delete_store(self, store_id: str, db: Session, reason: Optional[str] = None):
        """delete store method."""
        log_application_event(
            user_id=self.current_user.id,
            event="Attempting to delete store",
            data={"store_id": store_id, "reason": reason},
        )

        store = (
            db.query(Store)
            .filter(Store.id == store_id, Store.owner_id == self.current_user.id)
            .first()
        )

        if not store:
            log_audit_event(
                user_id=self.current_user.id,
                action="delete_store",
                status="failure",
                reason="Store not found or unauthorized",
            )
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Store not found or you are not authorized to delete it.",
            )

        try:
            store.store_status = StoreStatus.INACTIVE
            store.delete_reason = reason
            store.deleted_at = datetime.now()
            db.commit()
        except Exception as e:
            logger.error(f"Error deleting store: {str(e)}")
            log_audit_event(
                user_id=self.current_user.id,
                action="delete_store",
                status="failure",
                reason="Failed to update store status to inactive",
            )
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to update store status to inactive.",
            )

        log_audit_event(
            user_id=self.current_user.id,
            action="delete_store",
            status="success",
            data={"store_id": store_id, "reason": reason},
        )

        return {"message": "Store deleted (soft) successfully."}
