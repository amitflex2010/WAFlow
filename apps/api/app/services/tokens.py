"""Single-use links sent by email."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.security import digest, new_token
from app.models.tables import EmailToken

PASSWORD_RESET = "password_reset"
INVITATION = "invitation"


def issue(
    db: Session,
    purpose: str,
    email: str,
    ttl: timedelta,
    *,
    user_id: uuid.UUID | None = None,
    tenant_id: uuid.UUID | None = None,
    role: str | None = None,
) -> tuple[str, EmailToken]:
    """Add a token; return the raw value for the link and the row. The caller commits."""
    token = new_token()
    row = EmailToken(
        token_hash=digest(token),
        purpose=purpose,
        email=email,
        user_id=user_id,
        tenant_id=tenant_id,
        role=role,
        expires_at=datetime.now(UTC) + ttl,
    )
    db.add(row)
    return token, row


def consume(db: Session, token: str, purpose: str) -> EmailToken | None:
    """Use the token up. Two requests with the same token cannot both succeed."""
    row = db.scalar(
        select(EmailToken)
        .where(
            EmailToken.token_hash == digest(token),
            EmailToken.purpose == purpose,
            EmailToken.used_at.is_(None),
            EmailToken.expires_at > func.now(),
        )
        .with_for_update()
    )
    if row is not None:
        row.used_at = datetime.now(UTC)
    return row


def expire_unused(db: Session, purpose: str, email: str, tenant_id: uuid.UUID | None = None) -> None:
    """Kill the other links of this kind for this address. Given a tenant, only that tenant's."""
    statement = update(EmailToken).where(
        EmailToken.purpose == purpose, EmailToken.email == email, EmailToken.used_at.is_(None)
    )
    if tenant_id is not None:
        statement = statement.where(EmailToken.tenant_id == tenant_id)
    db.execute(statement.values(expires_at=func.now()))


def recent(db: Session, purpose: str, email: str, since: timedelta, tenant_id: uuid.UUID | None = None) -> int:
    """How many links of this kind went to this address lately. Given a tenant, only that tenant's count."""
    query = (
        select(func.count())
        .select_from(EmailToken)
        .where(EmailToken.purpose == purpose, EmailToken.email == email, EmailToken.created_at > func.now() - since)
    )
    if tenant_id is not None:
        query = query.where(EmailToken.tenant_id == tenant_id)
    return db.scalar(query) or 0
