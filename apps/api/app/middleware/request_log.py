"""One line per request. Never logs headers, cookies, query strings or bodies."""

import logging
import time
import uuid

from fastapi import Request

from app.core.correlation import set_correlation_id
from app.core.errors import error_response

logger = logging.getLogger("waflow.request")


async def log_request(request: Request, call_next):
    request_id = uuid.uuid4().hex
    set_correlation_id(request_id)
    started = time.perf_counter()
    status = 500
    try:
        try:
            response = await call_next(request)
        except Exception:
            # Handled here so the answer keeps the standard shape and its id.
            logger.exception("unhandled error", extra={"fields": {"request_id": request_id}})
            response = error_response(500, "internal_error", "Something went wrong. Try again.")
        status = response.status_code
        response.headers["X-Request-ID"] = request_id
        return response
    finally:
        logger.info(
            "request",
            extra={
                "fields": {
                    "request_id": request_id,
                    "method": request.method,
                    "path": request.url.path,
                    "status": status,
                    "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                }
            },
        )
