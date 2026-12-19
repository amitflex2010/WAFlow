"""What the super admin does to set a business up. Each call works inside one tenant at a time."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.context import TenantContext
from app.core.correlation import correlation_id
from app.core.db import set_context
from app.core.errors import ApiError
from app.core.security import hash_password
from app.integrations import secrets
from app.integrations.meta_whatsapp.client import MetaError
from app.models.tables import PlatformAdmin, Tenant, TenantUser, User, WhatsAppAccount
from app.schemas.platform import AdminOut, NewTenant, NumberOut, TenantDetail, WhatsAppIn
from app.schemas.tenant import TenantOut
from app.services import accounts, audit, sessions, whatsapp


def tenant_or_404(db: Session, tenant_id: uuid.UUID) -> Tenant:
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise ApiError(404, "not_found", "No such business.")
    return tenant


def _owner(db: Session, tenant_id: uuid.UUID) -> User | None:
    """The longest-standing active owner. The tenant context must already be set."""
    return db.scalar(
        select(User)
        .join(TenantUser, TenantUser.user_id == User.id)
        .where(TenantUser.tenant_id == tenant_id, TenantUser.role == "owner", TenantUser.status == "active")
        .order_by(TenantUser.created_at, TenantUser.id)
        .limit(1)
    )


def detail(db: Session, tenant: Tenant) -> TenantDetail:
    set_context(db, tenant_id=tenant.id)
    owner = _owner(db, tenant.id)
    number = db.scalar(
        select(WhatsAppAccount)
        .where(WhatsAppAccount.tenant_id == tenant.id, WhatsAppAccount.connection_status != "disconnected")
        .order_by(WhatsAppAccount.phone_number_id)
        .limit(1)
    )
    admin = None
    if owner:
        admin = AdminOut(full_name=owner.full_name, email=owner.email, must_change_password=owner.must_change_password)
    return TenantDetail(
        **TenantOut.model_validate(tenant).model_dump(),
        admin=admin,
        whatsapp=NumberOut.model_validate(number) if number else None,
    )


def create(db: Session, actor: uuid.UUID, body: NewTenant) -> Tenant:
    """The tenant and its admin, committed together."""
    try:
        user = accounts.create_user(db, body.admin.email, body.admin.password, body.admin.full_name)
    except accounts.EmailTaken:
        raise ApiError(409, "email_taken", "An account with this email already exists.") from None
    user.must_change_password = True
    tenant = accounts.create_tenant(db, user.id, body.name, timezone=body.timezone, created_by=actor)
    audit.record(
        db,
        "platform.tenant_created",
        tenant_id=tenant.id,
        actor_id=actor,
        resource_type="tenant",
        resource_id=tenant.id,
    )
    db.commit()
    return tenant


def connect(db: Session, actor: uuid.UUID, tenant_id: uuid.UUID, number: WhatsAppIn) -> None:
    """Connect the tenant's number; any other it had is disconnected. Commits."""
    context = TenantContext(db, tenant_id, "user", actor, correlation_id())
    set_context(db, tenant_id=tenant_id)
    try:
        account_id = whatsapp.connect(context, number.waba_id, number.phone_number_id, number.access_token).id
    except whatsapp.NumberInUse:
        db.rollback()
        raise ApiError(409, "number_in_use", "That number is connected to another business.") from None
    except secrets.SecretUnavailable:
        db.rollback()
        raise ApiError(503, "encryption_not_set_up", "The server cannot store tokens: set ENCRYPTION_KEY.") from None
    except MetaError as error:
        db.rollback()
        if error.kind == "token_invalid":
            raise ApiError(422, "whatsapp_rejected", "Meta rejected the access token.") from None
        if error.kind in ("unavailable", "rate_limited"):
            raise ApiError(502, "whatsapp_unavailable", "Meta did not answer. Try again.") from None
        raise ApiError(422, "whatsapp_rejected", "Meta did not accept these WhatsApp IDs for this token.") from None

    disconnect(db, actor, tenant_id, keep=account_id)


def disconnect(db: Session, actor: uuid.UUID, tenant_id: uuid.UUID, keep: uuid.UUID | None = None) -> None:
    """Disconnect the tenant's numbers, all but `keep`. Commits."""
    context = TenantContext(db, tenant_id, "user", actor, correlation_id())
    set_context(db, tenant_id=tenant_id)
    old = [a.id for a in whatsapp.accounts(context) if a.id != keep and a.connection_status != "disconnected"]
    # Each commit ends the tenant context, so it is set again before every step.
    for account_id in old:
        set_context(db, tenant_id=tenant_id)
        whatsapp.disconnect(context, account_id)


def reset_admin_password(db: Session, actor: uuid.UUID, tenant_id: uuid.UUID, password: str) -> None:
    tenant_or_404(db, tenant_id)
    set_context(db, tenant_id=tenant_id)
    owner = _owner(db, tenant_id)
    if owner is None:
        raise ApiError(404, "not_found", "This business has no admin.")
    if db.get(PlatformAdmin, owner.id):
        raise ApiError(409, "is_super_admin", "A super admin changes their own password.")
    owner.password_hash = hash_password(password)
    owner.must_change_password = True
    sessions.revoke_all(db, owner.id)
    audit.record(
        db,
        "platform.admin_password_reset",
        tenant_id=tenant_id,
        actor_id=actor,
        resource_type="user",
        resource_id=owner.id,
    )
    db.commit()
