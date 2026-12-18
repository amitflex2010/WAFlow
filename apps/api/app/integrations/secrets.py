"""Provider credentials. Business tables hold only the reference returned by store().

This local store encrypts with ENCRYPTION_KEY. A secrets manager replaces it for production (Sprint 12).
"""

import base64
import hashlib
import uuid

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import delete as sql_delete
from sqlalchemy import select

from app.core.config import settings
from app.core.context import TenantContext
from app.models.tables import Secret

_PREFIX = "local:"


class SecretUnavailable(Exception):
    pass


def _cipher() -> Fernet:
    if not settings.encryption_key:
        raise SecretUnavailable("ENCRYPTION_KEY is not set")
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(settings.encryption_key.encode()).digest()))


def _id(ref: str) -> uuid.UUID:
    try:
        return uuid.UUID(ref.removeprefix(_PREFIX))
    except ValueError:
        raise SecretUnavailable("not a secret reference") from None


def store(context: TenantContext, value: str) -> str:
    """The caller commits."""
    row = Secret(id=uuid.uuid4(), tenant_id=context.tenant_id, ciphertext=_cipher().encrypt(value.encode()).decode())
    context.db.add(row)
    context.db.flush()
    return f"{_PREFIX}{row.id}"


def read(context: TenantContext, ref: str) -> str:
    ciphertext = context.db.scalar(
        select(Secret.ciphertext).where(Secret.id == _id(ref), Secret.tenant_id == context.tenant_id)
    )
    if ciphertext is None:
        raise SecretUnavailable("no such secret")
    try:
        return _cipher().decrypt(ciphertext.encode()).decode()
    except InvalidToken:
        raise SecretUnavailable("the secret cannot be decrypted with this key") from None


def delete(context: TenantContext, ref: str) -> None:
    """The caller commits."""
    context.db.execute(sql_delete(Secret).where(Secret.id == _id(ref), Secret.tenant_id == context.tenant_id))
