from ....supabase.supabase_client import supabase
from ...utils.decorators import service_handler
from fastapi import HTTPException, status
import logging

logger = logging.getLogger(__name__)

class AnonymousManager:

    @staticmethod
    @service_handler("Create anonymous user")
    async def create_user():
        try:
            response = supabase.auth.sign_in_anonymously()
            return await response
        except Exception as e:
            logger.error(f"Error creating anonymous user: {str(e)}")
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Failed to create anonymous user: {e}")