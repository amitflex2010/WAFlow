"""Refuse an oversized upload before its body is read."""

from fastapi import Request

from app.core.errors import error_response
from app.services import documents

# The multipart wrapping around the file.
OVERHEAD = 64 * 1024


async def limit_upload(request: Request, call_next):
    if request.method == "POST" and request.url.path == "/api/v1/documents":
        length = request.headers.get("content-length", "")
        if not length.isdigit():
            return error_response(411, "length_required", "The upload did not say how large it is.")
        if int(length) > documents.MAX_BYTES + OVERHEAD:
            error = documents.too_large()
            return error_response(error.status, error.code, error.message)
    return await call_next(request)
