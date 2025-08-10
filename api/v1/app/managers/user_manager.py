#!/usr/bin/python3

from fastapi.encoders import jsonable_encoder
import os

from ..schemas.requests.user import UpdateUser
from ...utils.logger import logger
from ....supabase.supabase_client import supabase
from ...utils.exceptions import UserNotFound, InvalidCredentials

class UserManager:
    """This class is going to handle all user related logic"""

    @staticmethod
    async def _get_current_user():
        current_user = supabase.auth.get_user()
        if not current_user:
            raise UserNotFound()
        return current_user.user

    @staticmethod
    async def get_user_profile():
        """
        This helps to get a logged-in user's profile.
        :return:
        """
        return await UserManager._get_current_user()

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
            current_user_data = await UserManager._get_current_user()

            # Extract current data
            current_data = {
                "email": current_user_data.email,
                "first_name": current_user_data.user_metadata.get("first_name", ""),
                "last_name": current_user_data.user_metadata.get("last_name", ""),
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
                    "photo_url": updated_data["photo_url"],
                    "phone": updated_data["phone"],
                    "role": updated_data["role"],
                }
            })
            

            if not response.user:
                raise InvalidCredentials(detail="Failed to update user in Supabase Auth.")

            return {
                "message": "User updated successfully",
                "user_data": response.user.user_metadata
            }
        except Exception as e:
            logger.error(f"Error in get_and_update_user: {str(e)}")
            raise InvalidCredentials(detail=str(e))

    @staticmethod
    def send_password_reset_link(email) -> dict:

        # send user a email with a link to reset their password
        try:
            supabase.auth.reset_password_for_email(email, {"redirect_to": "https://martsplaza-frontend.onrender.com/resetpassword"})
            return {
                "message": "Password reset link sent successfully",
                "user_data": email
            }
        except Exception as e:
            logger.error(f"Error in send_password_reset_link: {str(e)}")
            raise InvalidCredentials(detail=str(e))
        

    @staticmethod
    async def update_user_password(request) -> dict:
        """
        Updates the user's password in Supabase Auth.
        :param request: The new password to set.
        :return: A dictionary containing the updated user data.
        """

        # Check if the new password and confirm password match
        # if possibly, the frontend can check this, there wouldn't be a reaseon to send an api call.
        if request.hashed_password == request.confirm_password:
            new_password = request.hashed_password
        else:
            raise InvalidCredentials(detail="Passwords do not match.")
        
        # Update the user's password in Supabase Auth
        try:
            response = supabase.auth.update_user({
                "password": new_password
            })
            if not response.user:
                raise InvalidCredentials(detail="Failed to update user password in Supabase Auth.")

            return {
                "message": "User password updated successfully",
                "user_data": response.user.user_metadata
            }
        
        # Handle any exceptions that occur during the update process
        except Exception as e:
            logger.error(f"Error in update_user_password: {str(e)}")
            raise InvalidCredentials(detail=str(e))