import uuid

from fastapi import APIRouter, Depends

from app.api.deps import require
from app.core.context import TenantContext
from app.schemas.whatsapp import AccountOut, MessageIn, MessageSent
from app.services import whatsapp

router = APIRouter(prefix="/api/v1/whatsapp", tags=["whatsapp"])


@router.get("/accounts", response_model=list[AccountOut])
def list_accounts(context: TenantContext = Depends(require("whatsapp.read"))):
    return whatsapp.accounts(context)


@router.get("/accounts/{account_id}/status", response_model=AccountOut)
def account_status(account_id: uuid.UUID, context: TenantContext = Depends(require("whatsapp.read"))):
    return whatsapp.refresh_status(context, account_id)


@router.delete("/accounts/{account_id}", status_code=204)
def disconnect(account_id: uuid.UUID, context: TenantContext = Depends(require("whatsapp.manage"))):
    whatsapp.disconnect(context, account_id)


@router.post("/messages", status_code=201, response_model=MessageSent)
def send_message(body: MessageIn, context: TenantContext = Depends(require("whatsapp.send"))):
    template = body.template if body.type == "template" else None
    message_id = whatsapp.send(
        context,
        body.account_id,
        body.to,
        text_body=body.text,
        template=(template.name, template.language, template.parameters) if template else None,
    )
    return MessageSent(provider_message_id=message_id)
