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


    def __init__(self, current_user: User):
        self.current_user = current_user

    def list_stores(self, status: Optional[str] = None):
        """
        Fetch all stores owned by the current user with optional filtering by status.
        """
        # Log the event for debugging or auditing
        log_application_event(
            user_id=self.current_user.id,
            event="Fetching stores with optional status filter",
            data={"status_filter": status}
        )

        print(f"Received status: {status}")  # Debugging

        # Define valid statuses
        valid_statuses = {"active", "suspended", "inactive"}

        # Ensure status is a string and convert it to lowercase for consistent comparison
        if isinstance(status, str):
            status = status.lower()  # Convert to lowercase for consistent comparison
            if status not in valid_statuses:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invalid status filter. Valid options are 'active', 'suspended', or 'inactive'."
                )

        print(f"stores:{StoreStatusEnum.ACTIVE.name}")
        # Initialize the base query for fetching stores
        query = supabase.table("stores").select("*").eq("owner_id", self.current_user.id).execute()
        

        # Apply filters based on the status
        # if status:
        #     if status == "active":
        #         query = query.eq("store_status", "ACTIVE").is_("deleted_at", None)  # Check for NULL (not deleted)
        #     elif status == "suspended":
        #         query = query.eq("store_status", "SUSPENDED").is_("deleted_at", None)  # Check for NULL (not deleted)
        #     elif status == "inactive":
        #         query = query.eq("store_status", "INACTIVE").is_("deleted_at", None)  # Check for NULL (not deleted)

        # print(f"Query with filters: {query}")  # Debugging

        # # Execute the query and fetch the results
        # response = query.execute()
        # print(f"Raw response from Supabase: {response}")  # Debugging

        # # Handle empty responses
        # if not response.data:
        #     raise HTTPException(
        #         status_code=status.HTTP_404_NOT_FOUND,
        #         detail="No stores found for the current user with the specified filter."
        #     )

        # # Return the response data
        return query.data


    # def __init__(self, current_user: User):
    #     self.current_user = current_user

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

    def suspend_store(self, store_id: str):
        """
        Suspend a store by changing its status using Supabase.
        """
        log_application_event(
            user_id=self.current_user.id,
            event="Admin attempting to suspend store",
            data={"store_id": store_id}
        )

        response = supabase.table("stores").update({"store_status": StoreStatusEnum.SUSPENDED.value.upper()}).eq("id",
                                                                                                  store_id).execute()

        if not response.data:
            log_audit_event(
                user_id=self.current_user.id,
                action="suspend_store",
                status="failure",
                reason="Failed to suspend store"
            )
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to suspend store."
            )

        log_audit_event(
            user_id=self.current_user.id,
            action="suspend",
            status="success",
            data={"store_id": store_id}
        )

        return {"message": "Store suspended successfully."}
    

   