from fastapi import Cookie, Depends
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import ApiError
from app.models.tables import AuthSession, User
from app.services import sessions

ACCESS_COOKIE = "waflow_access"
REFRESH_COOKIE = "waflow_refresh"


def current_session(
    access: str | None = Cookie(None, alias=ACCESS_COOKIE), db: Session = Depends(get_db)
) -> AuthSession:
    session = sessions.find_by_access(db, access) if access else None
    if session is None:
        raise ApiError(401, "unauthenticated", "Sign in to continue.")
    user = db.get(User, session.user_id)
    if user is None or user.status != "active":
        raise ApiError(401, "unauthenticated", "Sign in to continue.")
    return session
