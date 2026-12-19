import uuid

from fastapi import Cookie, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.context import TenantContext
from app.core.correlation import correlation_id
from app.core.db import get_db, set_context
from app.core.errors import ApiError
from app.core.permissions import permissions_for
from app.models.tables import AuthSession, PlatformAdmin, Tenant, TenantUser, User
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


def _refuse_temporary_password(db: Session, user_id: uuid.UUID) -> None:
    if db.get_one(User, user_id).must_change_password:
        raise ApiError(403, "password_change_required", "Choose your own password first.")


def tenant_context(
    request: Request, session: AuthSession = Depends(current_session), db: Session = Depends(get_db)
) -> TenantContext:
    """The only source of tenant identity for dashboard requests. Membership is re-checked every time."""
    _refuse_temporary_password(db, session.user_id)
    tenant_id = session.active_tenant_id
    role = status = None
    if tenant_id is not None:
        set_context(db, tenant_id=tenant_id)
        found = db.execute(
            select(TenantUser.role, Tenant.status)
            .join(Tenant, Tenant.id == TenantUser.tenant_id)
            .where(
                TenantUser.tenant_id == tenant_id,
                TenantUser.user_id == session.user_id,
                TenantUser.status == "active",
            )
        ).first()
        if found:
            role, status = found
    if tenant_id is None or role is None or status in ("cancelled", "deleted"):
        raise ApiError(403, "no_workspace", "You do not have access to this workspace.")
    if status == "suspended" and request.method not in ("GET", "HEAD", "OPTIONS"):
        raise ApiError(403, "tenant_suspended", "This business is suspended. Contact support.")
    return TenantContext(
        db=db,
        tenant_id=tenant_id,
        actor_type="user",
        actor_id=session.user_id,
        correlation_id=correlation_id(),
        role=role,
        permissions=permissions_for(role),
    )


def require(permission: str):
    def dependency(context: TenantContext = Depends(tenant_context)) -> TenantContext:
        if permission not in context.permissions:
            raise ApiError(403, "forbidden", "Your role does not allow this.")
        return context

    return dependency


def require_platform_admin(session: AuthSession = Depends(current_session), db: Session = Depends(get_db)) -> uuid.UUID:
    """Platform routes need this, never a tenant role. Returns the administrator's user id."""
    if db.get(PlatformAdmin, session.user_id) is None:
        raise ApiError(403, "forbidden", "Platform administrators only.")
    _refuse_temporary_password(db, session.user_id)
    return session.user_id
