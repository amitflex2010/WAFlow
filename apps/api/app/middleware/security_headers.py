"""Headers for every answer. The API serves data only: nothing may frame, sniff or cache it."""

from fastapi import Request

from app.core.config import settings

HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.update(HEADERS)
    if settings.cookie_secure:  # served over HTTPS
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response
