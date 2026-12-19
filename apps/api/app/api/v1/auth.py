from datetime import timedelta

from fastapi import APIRouter, BackgroundTasks, Cookie, Depends, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import ACCESS_COOKIE, REFRESH_COOKIE, current_session
from app.core.config import settings
from app.core.context import TenantContext
from app.core.correlation import correlation_id
from app.core.db import get_db, set_context
from app.core.errors import ApiError
from app.core.permissions import permissions_for
from app.core.security import hash_password, verify_password
from app.models.tables import AuthSession, Tenant, User
from app.schemas.auth import (
    AcceptInvitationRequest,
    ActiveTenantRequest,
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    MembershipOut,
    MeResponse,
    ResetPasswordRequest,
    UserOut,
)
from app.services import accounts, audit, email, members, sessions, throttle, tokens

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

REFRESH_PATH = "/api/v1/auth"
LOGIN_FAILURES = 5
RESET_LINKS_PER_HOUR = 3


def set_cookies(response: Response, access: str, refresh: str) -> None:
    for name, value, path, max_age in (
        (ACCESS_COOKIE, access, "/", settings.access_token_minutes * 60),
        (REFRESH_COOKIE, refresh, REFRESH_PATH, settings.refresh_token_days * 86400),
    ):
        response.set_cookie(
            name, value, max_age=max_age, path=path, httponly=True, samesite="lax", secure=settings.cookie_secure
        )


@router.post("/login", status_code=204)
def login(body: LoginRequest, response: Response, db: Session = Depends(get_db)):
    if throttle.blocked("login", body.email, LOGIN_FAILURES):
        raise ApiError(429, "too_many_attempts", "Too many attempts. Try again in 15 minutes.")
    user = accounts.authenticate(db, body.email, body.password)
    if user is None:
        throttle.record_failure("login", body.email)
        audit.record(db, "auth.login_failed", actor_type="system")
        db.commit()
        raise ApiError(401, "invalid_credentials", "Email or password is incorrect.")
    throttle.clear("login", body.email)
    memberships = accounts.memberships_of(db, user.id)
    tenant_id = memberships[0].tenant_id if memberships else None
    access, refresh = sessions.create(db, user.id, tenant_id)
    audit.record(db, "auth.login", tenant_id=tenant_id, actor_id=user.id)
    db.commit()
    set_cookies(response, access, refresh)


@router.post("/refresh", status_code=204)
def refresh(response: Response, token: str | None = Cookie(None, alias=REFRESH_COOKIE), db: Session = Depends(get_db)):
    try:
        if not token:
            raise sessions.InvalidRefresh
        access, new_refresh = sessions.rotate(db, token)
    except sessions.RefreshRaced:
        raise ApiError(401, "refresh_raced", "Try the request again.") from None
    except sessions.InvalidRefresh:
        raise ApiError(401, "unauthenticated", "Sign in to continue.") from None
    set_cookies(response, access, new_refresh)


@router.post("/logout", status_code=204)
def logout(
    response: Response,
    access: str | None = Cookie(None, alias=ACCESS_COOKIE),
    token: str | None = Cookie(None, alias=REFRESH_COOKIE),
    db: Session = Depends(get_db),
):
    user_id = sessions.revoke(db, access=access, refresh=token)
    if user_id is not None:
        audit.record(db, "auth.logout", actor_id=user_id)
        db.commit()
    response.delete_cookie(ACCESS_COOKIE, path="/")
    response.delete_cookie(REFRESH_COOKIE, path=REFRESH_PATH)


@router.post("/forgot-password", status_code=202)
def forgot_password(body: ForgotPasswordRequest, background: BackgroundTasks, db: Session = Depends(get_db)):
    """Always the same answer, so this cannot be used to find out who has an account."""
    user = db.scalar(select(User).where(User.email == body.email))
    hour = timedelta(hours=1)
    if user is not None and tokens.recent(db, tokens.PASSWORD_RESET, user.email, hour) < RESET_LINKS_PER_HOUR:
        token, _ = tokens.issue(db, tokens.PASSWORD_RESET, user.email, hour, user_id=user.id)
        audit.record(
            db, "auth.password_reset_requested", actor_type="system", resource_type="user", resource_id=user.id
        )
        db.commit()
        background.add_task(
            email.send,
            user.email,
            "Reset your WAFlow AI password",
            "Use this link to choose a new password. It works once and expires in 1 hour.\n\n"
            f"{settings.app_url}/reset-password?token={token}\n\nIf you did not ask for this, ignore this email.",
        )
    return {"detail": "If that email has an account, a reset link is on its way."}


@router.post("/reset-password", status_code=204)
def reset_password(body: ResetPasswordRequest, db: Session = Depends(get_db)):
    row = tokens.consume(db, body.token, tokens.PASSWORD_RESET)
    user = db.get(User, row.user_id) if row else None
    if user is None:
        raise ApiError(400, "invalid_link", "This link is invalid or has expired. Ask for a new one.")
    user.password_hash = hash_password(body.password)
    user.must_change_password = False
    sessions.revoke_all(db, user.id)
    tokens.expire_unused(db, tokens.PASSWORD_RESET, user.email)
    throttle.clear("login", user.email)
    audit.record(db, "auth.password_reset", actor_id=user.id, resource_type="user", resource_id=user.id)
    db.commit()


@router.post("/accept-invitation", status_code=204)
def accept_invitation(
    body: AcceptInvitationRequest,
    response: Response,
    access: str | None = Cookie(None, alias=ACCESS_COOKIE),
    db: Session = Depends(get_db),
):
    # Nothing is committed until the end, so a refused request leaves the link unused.
    row = tokens.consume(db, body.token, tokens.INVITATION)
    tenant = db.get(Tenant, row.tenant_id) if row else None
    if row is None or tenant is None or row.role is None or tenant.status not in ("pending", "active"):
        raise ApiError(400, "invalid_link", "This invitation is invalid or has expired.")

    signed_in = sessions.find_by_access(db, access) if access else None
    user = db.scalar(select(User).where(User.email == row.email))
    if user is not None:
        if signed_in is None or signed_in.user_id != user.id:
            raise ApiError(401, "sign_in_required", "Sign in as the invited address, then open the link again.")
    else:
        if not body.full_name or not body.password:
            raise ApiError(422, "validation_error", "Enter your name and a password.")
        try:
            user = accounts.create_user(db, row.email, body.password, body.full_name)
        except accounts.EmailTaken:
            raise ApiError(409, "email_taken", "An account with this email already exists.") from None
        signed_in = None

    set_context(db, tenant_id=tenant.id)
    members.join(TenantContext(db, tenant.id, "user", user.id, correlation_id()), user, row.role)
    cookies = None
    if signed_in is None:
        cookies = sessions.create(db, user.id, tenant.id)
    else:
        signed_in.active_tenant_id = tenant.id
    db.commit()
    if cookies:
        set_cookies(response, *cookies)


@router.get("/me", response_model=MeResponse)
def me(session: AuthSession = Depends(current_session), db: Session = Depends(get_db)):
    user = db.get_one(User, session.user_id)
    memberships = accounts.memberships_of(db, user.id)
    roles = {m.tenant_id: m.role for m in memberships}
    active = session.active_tenant_id if session.active_tenant_id in roles else None
    return MeResponse(
        user=UserOut(id=user.id, email=user.email, full_name=user.full_name),
        active_tenant_id=active,
        memberships=[
            MembershipOut(tenant_id=m.tenant_id, name=m.name, role=m.role, status=m.status) for m in memberships
        ],
        permissions=sorted(permissions_for(roles[active])) if active else [],
        is_platform_admin=accounts.is_platform_admin(db, user.id),
        must_change_password=user.must_change_password,
    )


@router.post("/change-password", status_code=204)
def change_password(
    body: ChangePasswordRequest,
    response: Response,
    session: AuthSession = Depends(current_session),
    db: Session = Depends(get_db),
):
    user = db.get_one(User, session.user_id)
    # The same counter as sign-in: a stolen session must not become a way to guess the password.
    if throttle.blocked("login", user.email, LOGIN_FAILURES):
        raise ApiError(429, "too_many_attempts", "Too many attempts. Try again in 15 minutes.")
    if not verify_password(user.password_hash, body.current_password):
        throttle.record_failure("login", user.email)
        raise ApiError(401, "invalid_credentials", "Your current password is incorrect.")
    if body.new_password == body.current_password:
        raise ApiError(422, "password_unchanged", "Choose a different password.")
    throttle.clear("login", user.email)
    tenant_id = session.active_tenant_id
    user.password_hash = hash_password(body.new_password)
    user.must_change_password = False
    sessions.revoke_all(db, user.id)
    access, refresh = sessions.create(db, user.id, tenant_id)
    audit.record(db, "auth.password_changed", actor_id=user.id, resource_type="user", resource_id=user.id)
    db.commit()
    set_cookies(response, access, refresh)


@router.put("/active-tenant", status_code=204)
def switch_tenant(
    body: ActiveTenantRequest, session: AuthSession = Depends(current_session), db: Session = Depends(get_db)
):
    if body.tenant_id not in {m.tenant_id for m in accounts.memberships_of(db, session.user_id)}:
        raise ApiError(404, "not_found", "No such workspace.")
    session.active_tenant_id = body.tenant_id
    db.commit()
