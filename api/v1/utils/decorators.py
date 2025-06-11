# utils/decorators.py

import logging
import inspect
from functools import wraps
from fastapi import HTTPException, status
from gotrue.errors import AuthApiError

logger = logging.getLogger(__name__)

def service_handler(action: str = "operation"):
    """
    Decorator to wrap service method calls with logging and error handling.
    Supports both sync and async functions.
    """
    def decorator(func):
        @wraps(func)
        async def async_wrapper(*args, **kwargs):
            logger.info(f"[START] {action}")
            try:
                result = await func(*args, **kwargs)
                logger.info(f"[SUCCESS] {action}")
                return result
            except HTTPException as http_exc:
                logger.warning(f"[HTTP ERROR] {action} - {http_exc.detail}")
                raise http_exc
            except AuthApiError as auth_err:
                logger.warning(f"[AUTH ERROR] {action} - {auth_err.message}")
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail=auth_err.message
                )
            except Exception as ex:
                logger.exception(f"[ERROR] {action} failed with exception")
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail=f"{action.capitalize()} failed due to internal error."
                )

        @wraps(func)
        def sync_wrapper(*args, **kwargs):
            logger.info(f"[START] {action}")
            try:
                result = func(*args, **kwargs)
                logger.info(f"[SUCCESS] {action}")
                return result
            except HTTPException as http_exc:
                logger.warning(f"[HTTP ERROR] {action} - {http_exc.detail}")
                raise http_exc
            except AuthApiError as auth_err:
                logger.warning(f"[AUTH ERROR] {action} - {auth_err.message}")
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail=auth_err.message
                )
            except Exception as ex:
                logger.exception(f"[ERROR] {action} failed with exception")
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail=f"{action.capitalize()} failed due to internal error."
                )

        return async_wrapper if inspect.iscoroutinefunction(func) else sync_wrapper

    return decorator
