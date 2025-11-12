#!/usr/bin/python3

from api.v1.utils.logger import logger
from fastapi import APIRouter, HTTPException, status
from typing import Any
from api.v1.app.user.managers.user_manager import UserManager
from api.v1.app.user.schemas.requests.user import UpdateUser, PasswordUpdate
from fastapi import Depends
from api.v1.utils.auth import get_current_user
from sqlalchemy.orm import Session
from api.v1.database.db import get_db
router = APIRouter(prefix="/api/v1/user", tags=["User Related Endpoints"])


@router.get("/me")
async def get_user_profile(
    current_user=Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Fetch current authenticated user details."""
    return await UserManager.get_user_profile(current_user.id, db)


@router.patch(
    "/update", status_code=status.HTTP_200_OK, summary="Fetch or update user profile"
)
async def update_user_profile(user_data: UpdateUser) -> Any:
    try:
        result = await UserManager.get_and_update_user(user_data.model_dump())
        return result
    except ValueError as e:
        logger.error(f"Error updating user profile: {str(e)}")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error(f"Unexpected error: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
        )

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


@router.post(
    "/password/reset", status_code=status.HTTP_200_OK, summary="Request password reset"
)
async def send_password_reset_link(email: str) -> Any:
    try:
        result = UserManager.send_password_reset_link(email)
        return result
    except ValueError as e:
        logger.error(f"Error sending password reset link: {str(e)}")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error(f"Unexpected error: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
        )


@router.patch(
    "/password/reset/new_password",
    status_code=status.HTTP_200_OK,
    summary="Update user password",
)
async def update_user_password(request: PasswordUpdate) -> Any:
    try:
        result = await UserManager.update_user_password(request)
        return result
    except ValueError as e:
        logger.error(f"Error updating user password: {str(e)}")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error(f"Unexpected error: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
        )
