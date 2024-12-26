from starlette.middleware.base import BaseHTTPMiddleware
import time
from starlette.requests import Request
from starlette.responses import Response
from logger import logger

class AuditLoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        start_time = time.time()
        response = await call_next(request)
        process_time = time.time() - start_time

        log_data = {
            "method": request.method,
            "url": request.url.path,
            "status_code": response.status_code,
            "process_time": f"{process_time:.4f}s",
            "client_ip": request.client.host,
        }
        logger.info(f"Audit log: {log_data}")
        return response
