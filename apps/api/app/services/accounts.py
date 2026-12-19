import re
import secrets
import uuid

from sqlalchemy import Row, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.db import set_context
from app.core.security import hash_password, verify_password
from app.models.tables import PlatformAdmin, Tenant, TenantUser, User
from app.services import audit


class EmailTaken(Exception):
    pass


def _unique_violation(error: IntegrityError) -> bool:
    return getattr(error.orig, "sqlstate", None) == "23505"


def create_user(db: Session, email: str, password: str, full_name: str) -> User:
    user = User(id=uuid.uuid4(), email=email, password_hash=hash_password(password), full_name=full_name)
    try:
        with db.begin_nested():
            db.add(user)
    except IntegrityError as error:
        if _unique_violation(error):
            raise EmailTaken from error
        raise
    return user


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:80] or "business"


def create_tenant(
    db: Session,
    owner_id: uuid.UUID,
    name: str,
    industry: str = "general",
    timezone: str = "Asia/Kolkata",
    created_by: uuid.UUID | None = None,
) -> Tenant:
    """A tenant owned by owner_id. The caller commits."""
    base = slug = _slug(name)
    while True:
        tenant = Tenant(id=uuid.uuid4(), name=name, slug=slug, industry=industry, timezone=timezone)
        try:
            with db.begin_nested():
                db.add(tenant)
            break
        except IntegrityError as error:
            if not _unique_violation(error):
                raise
            slug = f"{base}-{secrets.token_hex(3)}"
    set_context(db, tenant_id=tenant.id)
    db.add(TenantUser(tenant_id=tenant.id, user_id=owner_id, role="owner"))
    audit.record(
        db,
        "tenant.created",
        tenant_id=tenant.id,
        actor_id=created_by or owner_id,
        resource_type="tenant",
        resource_id=tenant.id,
    )
    return tenant


# Verified for unknown addresses too, so response time does not reveal who has an account.
_DUMMY_HASH = hash_password("no-such-account")


def authenticate(db: Session, email: str, password: str) -> User | None:
    user = db.scalar(select(User).where(User.email == email))
    ok = verify_password(user.password_hash if user else _DUMMY_HASH, password)
    return user if user and ok and user.status == "active" else None


def memberships_of(db: Session, user_id: uuid.UUID) -> list[Row[tuple[uuid.UUID, str, str, str]]]:
    """(tenant_id, name, role, status) for every workspace the person can open."""
    set_context(db, user_id=user_id)
    return list(
        db.execute(
            select(Tenant.id.label("tenant_id"), Tenant.name, TenantUser.role, Tenant.status)
            .join(TenantUser, TenantUser.tenant_id == Tenant.id)
            .where(
                TenantUser.user_id == user_id,
                TenantUser.status == "active",
                Tenant.status.not_in(("cancelled", "deleted")),
            )
            .order_by(TenantUser.created_at, Tenant.name)
        )
    )


def is_platform_admin(db: Session, user_id: uuid.UUID) -> bool:
    return db.get(PlatformAdmin, user_id) is not None
