"""Server-side sessions with a short access token and a rotating refresh token.

The refresh token is "<session id>.<secret>", so any old one can be recognised and treated as theft.
"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import digest, new_token
from app.models.tables import AuthSession


class InvalidRefresh(Exception):
    pass


class RefreshRaced(Exception):
    """The token was replaced a moment ago, by another tab or a parallel request."""


def _issue(session: AuthSession) -> tuple[str, str]:
    access, refresh = new_token(), f"{session.id.hex}.{new_token()}"
    now = datetime.now(UTC)
    session.access_hash = digest(access)
    session.access_expires_at = now + timedelta(minutes=settings.access_token_minutes)
    session.refresh_hash = digest(refresh)
    session.refresh_expires_at = now + timedelta(days=settings.refresh_token_days)
    return access, refresh


def create(db: Session, user_id: uuid.UUID, tenant_id: uuid.UUID | None) -> tuple[str, str]:
    """Return (access, refresh). The caller commits."""
    session = AuthSession(id=uuid.uuid4(), user_id=user_id, active_tenant_id=tenant_id)
    tokens = _issue(session)
    db.add(session)
    return tokens


def find_by_access(db: Session, access: str) -> AuthSession | None:
    return db.scalar(
        select(AuthSession).where(
            AuthSession.access_hash == digest(access),
            AuthSession.access_expires_at > func.now(),
            AuthSession.revoked_at.is_(None),
        )
    )


def _locked(db: Session, refresh: str) -> AuthSession | None:
    try:
        session_id = uuid.UUID(refresh.split(".", 1)[0])
    except ValueError:
        return None
    return db.scalar(select(AuthSession).where(AuthSession.id == session_id).with_for_update())


def rotate(db: Session, refresh: str) -> tuple[str, str]:
    """Exchange a refresh token for a new pair. Commits."""
    session = _locked(db, refresh)
    now = datetime.now(UTC)
    if session is None or session.revoked_at is not None or session.refresh_expires_at <= now:
        raise InvalidRefresh
    presented = digest(refresh)
    if presented != session.refresh_hash:
        grace = timedelta(seconds=settings.refresh_grace_seconds)
        if presented == session.previous_refresh_hash and session.rotated_at and now - session.rotated_at <= grace:
            raise RefreshRaced
        # An old token in use again: someone has a copy. End the session for everyone holding it.
        session.revoked_at = now
        db.commit()
        raise InvalidRefresh
    session.previous_refresh_hash, session.rotated_at = presented, now
    tokens = _issue(session)
    db.commit()
    return tokens


def revoke(db: Session, *, access: str | None, refresh: str | None) -> uuid.UUID | None:
    """End the session either token belongs to; return whose it was. The caller commits."""
    session = None
    if refresh and (candidate := _locked(db, refresh)):
        if digest(refresh) in (candidate.refresh_hash, candidate.previous_refresh_hash):
            session = candidate
    if session is None and access:
        session = db.scalar(select(AuthSession).where(AuthSession.access_hash == digest(access)))
    if session is None or session.revoked_at is not None:
        return None
    session.revoked_at = datetime.now(UTC)
    return session.user_id


def revoke_all(db: Session, user_id: uuid.UUID) -> None:
    db.execute(
        update(AuthSession)
        .where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=func.now())
    )
