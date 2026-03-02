import logging

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError

logger = logging.getLogger("nexusapi.error")


def _request_id(request: Request) -> str:
    return getattr(request.state, "request_id", "")


def _error_payload(request: Request, code: str, message: str):
    return {
        "error": code,
        "message": message,
        "request_id": _request_id(request),
    }


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException):
        detail = exc.detail
        if isinstance(detail, dict):
            code = detail.get("error", "http_error")
            message = detail.get("message", "Request failed")
        else:
            code = "http_error"
            message = str(detail)
        return JSONResponse(status_code=exc.status_code, content=_error_payload(request, code, message))

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        message = "; ".join([err.get("msg", "Invalid input") for err in exc.errors()])
        return JSONResponse(
            status_code=422,
            content=_error_payload(request, "validation_error", message),
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        logger.exception("unhandled_exception", extra={"extra": {"request_id": _request_id(request)}})
        return JSONResponse(
            status_code=500,
            content=_error_payload(request, "internal_error", "An unexpected error occurred"),
        )
