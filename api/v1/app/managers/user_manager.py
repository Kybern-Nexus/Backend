#!/usr/bin/python3

from fastapi import HTTPException, status
from fastapi.encoders import jsonable_encoder

from ..schemas.requests.user import UpdateUser
from ...utils.logger import logger
from ....supabase.supabase_client import supabase


class UserManager:
    """This class is going to handle all user related logic"""

    @staticmethod
    async def get_user_profile():
        """
        This helps to get a logged-in user's profile.
        :return:
        """
        response = supabase.auth.get_user()
        return response

    @staticmethod
    async def set_up_preference():
        return

    @staticmethod
    async def get_and_update_user(data_to_update: dict) -> dict:
        """
        Fetches current user data and optionally updates their profile in Supabase Auth.
        If `data_to_update` is None, returns the current user data. If fields in `data_to_update`
        are missing or empty, retains the current values.
        """
        try:
            # Fetch current user data
            current_user = supabase.auth.get_user()
            if not current_user:
                raise HTTPException(status_code=404, detail="User not found.")
            current_user_data = current_user.user

            # Extract current data
            current_data = {
                "email": current_user_data.email,
                "first_name": current_user_data.user_metadata.get("first_name", ""),
                "last_name": current_user_data.user_metadata.get("last_name", ""),
                "location": current_user_data.user_metadata.get("location", ""),
                "photo_url": current_user_data.user_metadata.get("photo_url", ""),
                "phone": current_user_data.user_metadata.get("phone", ""),
                "role": current_user_data.user_metadata.get("role", None),
            }

            # If no update data is provided, return the current user data
            if data_to_update is None:
                return current_data

            # Merge current data with the update data, preserving existing values
            updated_data = {
                key: data_to_update.get(key) if data_to_update.get(key) not in [None, ""] else value
                for key, value in current_data.items()
            }

            # Proceed to update user data
            response = supabase.auth.update_user({
                "email": updated_data["email"],
                "data": {
                    "first_name": updated_data["first_name"],
                    "last_name": updated_data["last_name"],
                    "location": updated_data["location"],
                    "photo_url": updated_data["photo_url"],
                    "phone": updated_data["phone"],
                    "role": updated_data["role"],
                }
            })

            if not response.user:
                raise HTTPException(status_code=400, detail="Failed to update user in Supabase Auth.")

            return {
                "message": "User updated successfully",
                "user_data": response.user.user_metadata
            }
        except Exception as e:
            logger.error(f"Error in get_and_update_user: {str(e)}")
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
