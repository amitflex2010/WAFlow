import hmac
import json

from fastapi import APIRouter, Depends, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import get_db
from app.core.errors import ApiError
from app.services import webhooks

router = APIRouter(prefix="/api/v1/webhooks", tags=["webhooks"])

MAX_BODY = 3 * 1024 * 1024


@router.get("/meta/whatsapp", response_class=PlainTextResponse)
def verify(
    mode: str = Query("", alias="hub.mode"),
    token: str = Query("", alias="hub.verify_token"),
    challenge: str = Query("", alias="hub.challenge"),
):
    expected = settings.meta_verify_token
    if not expected or mode != "subscribe" or not hmac.compare_digest(token.encode(), expected.encode()):
        raise ApiError(403, "forbidden", "Verification failed.")
    return challenge


async def _raw_body(request: Request) -> bytes:
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY:
            raise ApiError(413, "too_large", "The body is too large.")
    return bytes(body)


@router.post("/meta/whatsapp")
async def receive(request: Request, db: Session = Depends(get_db)):
    """Verify, store and answer quickly. Processing happens elsewhere (Sprint 4)."""
    body = await _raw_body(request)
    header = request.headers.get("x-hub-signature-256", "")
    if not webhooks.signature_matches(settings.meta_app_secret, body, header):
        raise ApiError(401, "invalid_signature", "The signature does not match.")
    try:
        payload = json.loads(body)
    except ValueError:
        payload = None
    if not isinstance(payload, dict):
        raise ApiError(400, "invalid_payload", "The body is not a JSON object.")
    await run_in_threadpool(webhooks.store, db, payload)
    return {"status": "received"}
