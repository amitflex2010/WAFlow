"""Which model key a tenant's calls use: its own if it saved one, otherwise the platform's shared key.

A tenant with its own key never falls back to the shared one.
"""

from datetime import UTC, datetime

from sqlalchemy import select

from app.core.config import settings
from app.core.context import TenantContext
from app.core.errors import ApiError
from app.integrations import secrets
from app.integrations.llm.base import LLMError
from app.integrations.llm.openai import OpenAIProvider
from app.models.tables import TenantModelKey
from app.services import audit

# Failures the tenant has to act on, shown on its screen.
_KEY_PROBLEMS = ("unauthorized", "quota", "key_unreadable")


def _row(context: TenantContext) -> TenantModelKey | None:
    return context.db.scalar(select(TenantModelKey).where(TenantModelKey.tenant_id == context.tenant_id))


def available(context: TenantContext) -> bool:
    return bool(settings.openai_api_key or _row(context))


def provider(context: TenantContext) -> tuple[OpenAIProvider, str]:
    """The provider to call, and whose key it holds: "shared" or "tenant"."""
    row = _row(context)
    if row is None:
        return OpenAIProvider(), "shared"
    try:
        return OpenAIProvider(secrets.read(context, row.secret_ref)), "tenant"
    except secrets.SecretUnavailable:
        note(context, "tenant", "key_unreadable")
        return OpenAIProvider(""), "tenant"  # fails; it must not become the shared key


def note(context: TenantContext, key_source: str, code: str | None) -> None:
    """Remember how the tenant's own key fared. None: it worked. The caller commits."""
    if key_source != "tenant" or (code is not None and code not in _KEY_PROBLEMS):
        return
    if row := _row(context):
        row.last_error = code


def status(context: TenantContext) -> dict:
    row = _row(context)
    return {
        "own_key": row is not None,
        "last4": row.last4 if row else None,
        "last_error": row.last_error if row else None,
    }


def save(context: TenantContext, key: str) -> None:
    """Try the key with a one-word embedding, then keep it encrypted. Commits."""
    context.db.commit()  # no transaction while the provider answers
    try:
        OpenAIProvider(key).create_embeddings(["ok"])
    except LLMError as error:
        if error.code == "unauthorized":
            raise ApiError(422, "key_rejected", "OpenAI did not accept this key.") from None
        if error.code == "quota":
            raise ApiError(422, "key_no_credit", "This key has no credit left.") from None
        raise ApiError(502, "provider_unavailable", "The key could not be checked. Try again.") from None

    ref = secrets.store(context, key)  # first: storing flushes, and a new row needs the reference
    row = _row(context)
    if row is None:
        row = TenantModelKey(tenant_id=context.tenant_id, secret_ref=ref)
        context.db.add(row)
    else:
        secrets.delete(context, row.secret_ref)
        row.secret_ref = ref
    row.last4, row.last_error, row.updated_at = key[-4:], None, datetime.now(UTC)
    audit.by(context, "model_key.saved", "tenant", context.tenant_id)
    context.db.commit()


def remove(context: TenantContext) -> None:
    if row := _row(context):
        secrets.delete(context, row.secret_ref)
        context.db.delete(row)
        audit.by(context, "model_key.removed", "tenant", context.tenant_id)
        context.db.commit()
