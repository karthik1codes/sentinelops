"""Consistent JSON error responses."""

from __future__ import annotations

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from backend.core.security import redact_secrets


def error_payload(code: str, message: str, details: object | None = None) -> dict:
    payload: dict = {
        "error": {
            "code": code,
            "message": redact_secrets(message),
            "timestamp": None,
        }
    }
    from datetime import datetime, timezone

    payload["error"]["timestamp"] = datetime.now(timezone.utc).isoformat()
    if details is not None:
        payload["error"]["details"] = details
    return payload


async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    detail = exc.detail
    if isinstance(detail, dict):
        code = str(detail.get("code", "HTTP_ERROR"))
        message = str(detail.get("message", "Request failed."))
    else:
        code = "HTTP_ERROR" if exc.status_code < 500 else "INTERNAL_ERROR"
        message = str(detail)
    return JSONResponse(error_payload(code, message), status_code=exc.status_code)


async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    details = [
        {"location": list(e.get("loc", [])), "message": redact_secrets(str(e.get("msg", "")))}
        for e in exc.errors()
    ]
    return JSONResponse(
        error_payload("VALIDATION_ERROR", "Request validation failed.", details),
        status_code=422,
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    # Never leak stack traces or secrets to callers.
    return JSONResponse(
        error_payload("INTERNAL_ERROR", "An unexpected error occurred."),
        status_code=500,
    )
