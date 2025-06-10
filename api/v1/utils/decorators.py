# utils/decorators.py

import logging
from functools import wraps
from fastapi import HTTPException, status

logger = logging.getLogger(__name__)

def service_handler(action: str = "operation"):
    """
    Decorator to wrap service method calls with logging and error handling.
    """
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            logger.info(f"[START] {action}")
            try:
                result = func(*args, **kwargs)
                logger.info(f"[SUCCESS] {action}")
                return result
            except HTTPException as http_exc:
                logger.warning(f"[HTTP ERROR] {action} - {http_exc.detail}")
                raise http_exc
            except Exception as ex:
                logger.exception(f"[ERROR] {action} failed with exception")
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail=f"{action.capitalize()} failed due to internal error."
                )
        return wrapper
    return decorator
