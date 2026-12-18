"""Refuse state-changing requests that a browser sends on behalf of another site."""

from fastapi import Request

from app.core.config import settings
from app.core.errors import error_response

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


async def check_origin(request: Request, call_next):
    origin = request.headers.get("origin")
    if request.method in UNSAFE_METHODS and origin is not None and origin not in settings.allowed_origins:
        return error_response(403, "origin_not_allowed", "Request origin is not allowed.")
    return await call_next(request)
