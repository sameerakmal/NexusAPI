import logging
import time
import uuid

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware

logger = logging.getLogger("nexusapi.request")


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        request_id = str(uuid.uuid4())
        request.state.request_id = request_id
        started = time.perf_counter()

        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            response.headers["X-Request-ID"] = request_id
            return response
        finally:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            logger.info(
                "request_processed",
                extra={
                    "extra": {
                        "request_id": request_id,
                        "method": request.method,
                        "path": request.url.path,
                        "organisation_id": getattr(request.state, "organisation_id", None),
                        "user_id": getattr(request.state, "user_id", None),
                        "status": status_code,
                        "duration_ms": duration_ms,
                    }
                },
            )
