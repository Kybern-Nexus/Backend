from typing import Optional
import uuid
from fastapi import HTTPException, Query, status
from fastapi.responses import JSONResponse
from ..schemas.requests.store import StoreCreateRequest, StoreUpdateRequest, StoreStatusEnum
from ...utils.auth2 import User
from ...utils.logging import log_audit_event, log_application_event
from ....supabase.supabase_client import supabase
from pydantic import HttpUrl


class StoreManagement:
    def __init__(self, current_user: User):
        self.current_user = current_user
        print(f"From StoreManager {self.current_user}")

    def create_store(self, store_data: StoreCreateRequest):
        print(store_data.json())
        """
        Handles the creation of a store using Supabase.
        """
        log_application_event(
            user_id=self.current_user.id,
            event="Attempting to create a store",
            data=store_data.model_dump()
        )

        # Check if the user already has an active or suspended store
        existing_store_query = supabase.table("stores").select("*").eq("owner_id", self.current_user.id).in_("store_status", ["ACTIVE", "SUSPENDED"]).execute()

        # If the user already has an active or suspended store, raise an error
        if existing_store_query.data:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="You already have an active or suspended store. You can only have one active or suspended store."
            )

        # Check if there is an inactive store (the user can still create a new store)
        inactive_store_query = supabase.table("stores").select("*").eq("owner_id", self.current_user.id).eq("store_status", "INACTIVE").execute()

        # If there is an inactive store, allow the user to create a new one
        if inactive_store_query.data:
            log_application_event(
                user_id=self.current_user.id,
                event="Creating a new store after previous store was marked inactive",
                data={"store_name": store_data.store_name}
            )

        # Check if a store with the same name exists
        response = supabase.table("stores").select("*").eq("store_name", store_data.store_name).execute()
        if response.data:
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

        # Insert new store
        store_payload = {
            "id": str(uuid.uuid4()),
            "store_name": store_data.store_name,
            "description": store_data.description,
            "logo_url": store_data.logo_url,
            "location": store_data.location,  # Added location field
            "store_status": store_data.store_status.value.upper(),
            "owner_id": self.current_user.id
        }
        for key, value in store_payload.items():
            if isinstance(value, HttpUrl):
                store_payload[key] = str(value)

        response = supabase.table("stores").insert(store_payload).execute()

        if not response.data:
            log_audit_event(
                user_id=self.current_user.id,
                action="create_store",
                status="failure",
                reason="Failed to create store"
            )
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to create store."
            )

        log_audit_event(
            user_id=self.current_user.id,
            action="create_store",
            status="success",
            data=store_payload
        )

        return response.data[0]



    def update_store(self, store_id: str, update_data: StoreUpdateRequest):
        """
        Handles updating a store's information using Supabase.
        """
        log_application_event(
            user_id=self.current_user.id,
            event="Attempting to update store",
            data={"store_id": store_id, **update_data.model_dump(exclude_unset=True)}
        )

        # Check if the store exists and belongs to the current user
        response = supabase.table("stores").select("*").eq("id", store_id).eq("owner_id",
                                                                              self.current_user.id).execute()
        if not response.data:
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

        # Update the store
        update_payload = update_data.model_dump(exclude_unset=True)
        if "logo_url" in update_payload:
            update_payload["logo_url"] = str(update_payload["logo_url"])
        if "store_status" in update_payload:
            update_payload["store_status"] = update_data.store_status.value.upper()
            
        response = supabase.table("stores").update(update_payload).eq("id", store_id).execute()

        if not response.data:
            log_audit_event(
                user_id=self.current_user.id,
                action="update_store",
                status="failure",
                reason="Failed to update store"
            )
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to update store."
            )

        log_audit_event(
            user_id=self.current_user.id,
            action="update_store",
            status="success",
            data=update_payload
        )

        return response.data[0]


    def get_store(self):
        """
        Fetch the store owned by the current user, only if the store is active or suspended.
        """
        # Log the event for debugging or auditing
        log_application_event(
            user_id=self.current_user.id,
            event="Fetching store owned by the user",
            data={"user_id": self.current_user.id}
        )

        print(f"Fetching store for user with ID: {self.current_user.id}")  # Debugging

        # Adjust the query to use the correct enum values for store status (e.g., ACTIVE, SUSPENDED)
        query = supabase.table("stores").select("*").eq("owner_id", self.current_user.id).in_("store_status", ["ACTIVE", "SUSPENDED"]).execute()

        # Handle the case where no store is found or the store is inactive
        if not query.data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Store not found for the current user or the store is inactive."
            )

        # Return the user's store data
        return query.data[0]  # Since the user can only have one store, return the first result



    def delete_store(self, store_id: str, reason: Optional[str] = None):
        """
        Soft delete a store by changing its status to 'inactive' and store the reason.
        """
        log_application_event(
            user_id=self.current_user.id,
            event="Attempting to delete store",
            data={"store_id": store_id, "reason": reason}
        )

        # Check if the store exists and belongs to the current user
        response = supabase.table("stores").select("*").eq("id", store_id).eq("owner_id", self.current_user.id).execute()
        if not response.data:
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

        # Soft delete by updating the store's status to 'inactive' and adding the reason
        update_data = {"store_status": "INACTIVE", "delete_reason": reason}
        response = supabase.table("stores").update(update_data).eq("id", store_id).execute()

        if not response.data:
            log_audit_event(
                user_id=self.current_user.id,
                action="delete_store",
                status="failure",
                reason="Failed to update store status to inactive"
            )
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to update store status to inactive."
            )

        log_audit_event(
            user_id=self.current_user.id,
            action="delete_store",
            status="success",
            data={"store_id": store_id, "reason": reason}
        )

        return {"message": "Store has been marked as inactive and is no longer visible to the user.", "reason": reason}

    # def suspend_store(self, store_id: str):
    #     """
    #     Suspend a store by changing its status using Supabase.
    #     """
    #     log_application_event(
    #         user_id=self.current_user.id,
    #         event="Admin attempting to suspend store",
    #         data={"store_id": store_id}
    #     )

    #     response = supabase.table("stores").update({"store_status": StoreStatusEnum.SUSPENDED.value.upper()}).eq("id",
    #                                                                                               store_id).execute()

    #     if not response.data:
    #         log_audit_event(
    #             user_id=self.current_user.id,
    #             action="suspend_store",
    #             status="failure",
    #             reason="Failed to suspend store"
    #         )
    #         raise HTTPException(
    #             status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
    #             detail="Failed to suspend store."
    #         )

    #     log_audit_event(
    #         user_id=self.current_user.id,
    #         action="suspend",
    #         status="success",
    #         data={"store_id": store_id}
    #     )

    #     return {"message": "Store suspended successfully."}
    

   