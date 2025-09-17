"""Store managers."""

import uuid
import logging
from typing import Optional
from fastapi import HTTPException, Response, status
from pydantic import HttpUrl
from api.v1.app.schemas.requests.store import StoreCreateRequest, StoreUpdateRequest
from api.v1.utils.auth2 import User
from api.v1.utils.logging import log_audit_event, log_application_event
from api.v1.utils.decorators import service_handler
from api.supabase.supabase_client import supabase

logger = logging.getLogger(__name__)


class StoreManager:
    """store manager."""

    def __init__(self, current_user: User):
        self.current_user = current_user
        logger.info(f"StoreManager initialized for user {self.current_user.id}")

    @service_handler("Create store")
    def create_store(self, store_data: StoreCreateRequest):
        """create store method."""
        log_application_event(
            user_id=self.current_user.id,
            event="Attempting to create a store",
            data=store_data.model_dump(),
        )

        existing_store_query = (
            supabase.table("stores")
            .select("*")
            .eq("owner_id", self.current_user.id)
            .in_("store_status", ["ACTIVE", "SUSPENDED"])
            .execute()
        )
        if existing_store_query.data:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="You already have an active store",
            )

        inactive_store_query = (
            supabase.table("stores")
            .select("*")
            .eq("owner_id", self.current_user.id)
            .eq("store_status", "INACTIVE")
            .execute()
        )
        if inactive_store_query.data:
            log_application_event(
                user_id=self.current_user.id,
                event="Creating a new store after previous store was marked inactive",
                data={"store_name": store_data.store_name},
            )

        response = (
            supabase.table("stores")
            .select("*")
            .eq("store_name", store_data.store_name)
            .execute()
        )
        if response.data:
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

        store_payload = {
            "id": str(uuid.uuid4()),
            "store_name": store_data.store_name,
            "description": store_data.description,
            "logo_url": str(store_data.logo_url),
            "location": store_data.location,
            "store_status": store_data.store_status.value.upper(),
            "owner_id": self.current_user.id,
        }

        response = supabase.table("stores").insert(store_payload).execute()
        if not response.data:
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
            data=store_payload,
        )

        return {"message": "Store created successfully.", "data": response.data[0]}

    @service_handler("Update store")
    def update_store(self, store_id: str, update_data: StoreUpdateRequest):
        """update store method."""
        log_application_event(
            user_id=self.current_user.id,
            event="Attempting to update store",
            data={"store_id": store_id, **update_data.model_dump(exclude_unset=True)},
        )

        response = (
            supabase.table("stores")
            .select("*")
            .eq("id", store_id)
            .eq("owner_id", self.current_user.id)
            .execute()
        )
        if not response.data:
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

        update_payload = update_data.model_dump(exclude_unset=True)
        if "logo_url" in update_payload:
            update_payload["logo_url"] = str(update_payload["logo_url"])
        if "store_status" in update_payload:
            update_payload["store_status"] = update_data.store_status.value.upper()

        response = (
            supabase.table("stores").update(update_payload).eq("id", store_id).execute()
        )
        if not response.data:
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

        return {"message": "Store updated successfully.", "data": response.data[0]}

    @service_handler("Get store")
    def get_store(self):
        """get store method."""
        log_application_event(
            user_id=self.current_user.id,
            event="Fetching store owned by the user",
            data={"user_id": self.current_user.id},
        )

        query = (
            supabase.table("stores")
            .select("*")
            .eq("owner_id", self.current_user.id)
            .in_("store_status", ["ACTIVE", "SUSPENDED"])
            .execute()
        )
        if not query.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Store not found"
            )

        return {"message": "Store fetched successfully.", "data": query.data[0]}

    @service_handler("Delete store")
    def delete_store(self, store_id: str, reason: Optional[str] = None):
        """delete store method."""
        log_application_event(
            user_id=self.current_user.id,
            event="Attempting to delete store",
            data={"store_id": store_id, "reason": reason},
        )

        response = (
            supabase.table("stores")
            .select("*")
            .eq("id", store_id)
            .eq("owner_id", self.current_user.id)
            .execute()
        )
        if not response.data:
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

        update_data = {"store_status": "INACTIVE", "delete_reason": reason}
        response = (
            supabase.table("stores").update(update_data).eq("id", store_id).execute()
        )
        if not response.data:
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
