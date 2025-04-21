#!/usr/bin/python3

from ...utils.logger import logger
from fastapi import APIRouter, HTTPException, status, Request
from typing import Any
from ..managers.user_manager import UserManager
from ..schemas.requests.user import UpdateUser


router = APIRouter(prefix="/api/v1/user", tags=["User Related Endpoints"])


@router.get("/me")
async def get_user_profile():

    return await UserManager.get_user_profile()


@router.patch("/update", status_code=status.HTTP_200_OK, summary="Fetch or update user profile")
async def update_user_profile(user_data: UpdateUser) -> Any:
    try:
        result = await UserManager.get_and_update_user(user_data.model_dump())
        return result
    except ValueError as e:
        logger.error(f"Error updating user profile: {str(e)}")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error(f"Unexpected error: {str(e)}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))

    # try:
    #     update_data = await request.json()
    #     result = await UserManager.get_and_update_user(data_to_update=update_data)
    #     return result
    # except ValueError as e:
    #     logger.error(f"Error updating user profile: {str(e)}")
    #     raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    # except Exception as e:
    #     logger.error(f"Unexpected error: {str(e)}")
    #     raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))