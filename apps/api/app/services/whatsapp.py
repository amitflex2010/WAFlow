"""A business's WhatsApp numbers: connecting, checking, disconnecting and sending."""

import uuid

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.core.context import TenantContext
from app.core.errors import ApiError
from app.integrations import secrets
from app.integrations.meta_whatsapp.client import MetaClient, MetaError
from app.models.tables import WhatsAppAccount
from app.services import audit


class NumberInUse(Exception):
    pass


def accounts(context: TenantContext) -> list[WhatsAppAccount]:
    query = select(WhatsAppAccount).where(WhatsAppAccount.tenant_id == context.tenant_id)
    return list(context.db.scalars(query.order_by(WhatsAppAccount.display_phone_number)))


def get_account(context: TenantContext, account_id: uuid.UUID) -> WhatsAppAccount:
    account = context.db.scalar(
        select(WhatsAppAccount).where(WhatsAppAccount.tenant_id == context.tenant_id, WhatsAppAccount.id == account_id)
    )
    if account is None:
        raise ApiError(404, "not_found", "No such WhatsApp account.")
    return account


def _live_owner(context: TenantContext, phone_number_id: str) -> uuid.UUID | None:
    return context.db.execute(text("select whatsapp_tenant(:n)"), {"n": phone_number_id}).scalar()


def connect(context: TenantContext, waba_id: str, phone_number_id: str, token: str) -> WhatsAppAccount:
    """Store a number after Meta confirms the token can read it. Commits."""
    number = MetaClient(token).get_phone_number(phone_number_id)
    owner = _live_owner(context, phone_number_id)
    if owner is not None and owner != context.tenant_id:
        raise NumberInUse

    account = context.db.scalar(
        select(WhatsAppAccount).where(
            WhatsAppAccount.tenant_id == context.tenant_id, WhatsAppAccount.phone_number_id == phone_number_id
        )
    )
    if account is None:
        account = WhatsAppAccount(id=uuid.uuid4(), tenant_id=context.tenant_id, phone_number_id=phone_number_id)
        context.db.add(account)
    elif account.access_token_secret_ref:
        secrets.delete(context, account.access_token_secret_ref)
    account.waba_id = waba_id
    account.display_phone_number = str(number.get("display_phone_number", ""))[:32]
    account.business_name = str(number.get("verified_name", ""))[:200]
    account.quality_status = number.get("quality_rating")
    account.connection_status = "connected"
    try:
        # Storing the secret flushes, so a clash on the number can surface from either line.
        account.access_token_secret_ref = secrets.store(context, token)
        context.db.flush()
    except IntegrityError as error:
        if getattr(error.orig, "sqlstate", None) != "23505":
            raise
        context.db.rollback()
        raise NumberInUse from None
    audit.by(context, "whatsapp.connected", "whatsapp_account", account.id, phone_number_id=phone_number_id)
    context.db.commit()
    return account


def disconnect(context: TenantContext, account_id: uuid.UUID) -> None:
    account = get_account(context, account_id)
    if account.access_token_secret_ref:
        secrets.delete(context, account.access_token_secret_ref)
    account.access_token_secret_ref = None
    account.connection_status = "disconnected"
    audit.by(context, "whatsapp.disconnected", "whatsapp_account", account.id)
    context.db.commit()


def _client(context: TenantContext, account: WhatsAppAccount) -> MetaClient:
    if account.connection_status == "disconnected" or not account.access_token_secret_ref:
        raise ApiError(409, "whatsapp_disconnected", "This number is not connected.")
    try:
        return MetaClient(secrets.read(context, account.access_token_secret_ref))
    except secrets.SecretUnavailable:
        raise ApiError(409, "whatsapp_token_invalid", "The stored token cannot be used. Reconnect.") from None


def _failed(context: TenantContext, account: WhatsAppAccount, error: MetaError) -> ApiError:
    """Remember a dead token, and turn Meta's answer into ours."""
    if error.kind == "token_invalid":
        account.connection_status = "token_invalid"
        audit.by(context, "whatsapp.token_invalid", "whatsapp_account", account.id, code=error.code)
        context.db.commit()
    status, code, message = {
        "token_invalid": (409, "whatsapp_token_invalid", "Meta rejected the access token. Reconnect the number."),
        "outside_window": (409, "outside_service_window", "Over 24 hours since their last message. Use a template."),
        "rate_limited": (429, "whatsapp_rate_limited", "WhatsApp is limiting sends. Try again shortly."),
        "unavailable": (502, "whatsapp_unavailable", "WhatsApp did not answer. Try again."),
        "rejected": (422, "whatsapp_rejected", "WhatsApp refused the request."),
    }[error.kind]
    return ApiError(status, code, message, {"provider_code": error.code})


def refresh_status(context: TenantContext, account_id: uuid.UUID) -> WhatsAppAccount:
    """Ask Meta how the number is doing."""
    account = get_account(context, account_id)
    if account.connection_status == "disconnected":
        return account
    try:
        number = _client(context, account).get_phone_number(account.phone_number_id)
    except MetaError as error:
        if error.kind != "token_invalid":
            raise _failed(context, account, error) from None
        _failed(context, account, error)
        return account
    account.connection_status = "connected"
    account.quality_status = number.get("quality_rating")
    context.db.commit()
    return account


def send(
    context: TenantContext,
    account_id: uuid.UUID,
    to: str,
    *,
    text_body: str | None = None,
    template: tuple[str, str, list[str]] | None = None,
) -> str:
    """Send one message and return Meta's id for it. Commits. Message history arrives in Sprint 4."""
    account = get_account(context, account_id)
    client = _client(context, account)
    try:
        if template:
            message_id = client.send_template(account.phone_number_id, to, *template)
        else:
            message_id = client.send_text(account.phone_number_id, to, text_body or "")
    except MetaError as error:
        raise _failed(context, account, error) from None
    audit.by(
        context,
        "whatsapp.message_sent",
        "whatsapp_account",
        account.id,
        provider_message_id=message_id,
        type="template" if template else "text",
    )
    context.db.commit()
    return message_id
