"""Every query filters by the context's tenant, in addition to row-level security."""

import uuid

from sqlalchemy import Row, select
from sqlalchemy.orm import Session

from app.core.context import TenantContext
from app.models.tables import TenantUser, User


def _members(context: TenantContext):
    return (
        select(TenantUser.id, User.id.label("user_id"), User.email, User.full_name, TenantUser.role, TenantUser.status)
        .join(User, User.id == TenantUser.user_id)
        .where(TenantUser.tenant_id == context.tenant_id)
    )


def list_members(context: TenantContext) -> list[Row]:
    return list(context.db.execute(_members(context).order_by(User.email)))


def get_member(context: TenantContext, member_id: uuid.UUID) -> Row | None:
    return context.db.execute(_members(context).where(TenantUser.id == member_id)).first()


def find_by_user(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID) -> TenantUser | None:
    return db.scalar(select(TenantUser).where(TenantUser.tenant_id == tenant_id, TenantUser.user_id == user_id))


def lock_member(context: TenantContext, member_id: uuid.UUID) -> TenantUser | None:
    return context.db.scalar(
        select(TenantUser)
        .where(TenantUser.tenant_id == context.tenant_id, TenantUser.id == member_id)
        .with_for_update()
    )


def lock_owner_count(context: TenantContext) -> int:
    """Count owners while holding their rows, so two demotions cannot both succeed."""
    owners = context.db.scalars(
        select(TenantUser.id)
        .where(TenantUser.tenant_id == context.tenant_id, TenantUser.role == "owner", TenantUser.status == "active")
        .order_by(TenantUser.id)
        .with_for_update()
    )
    return len(list(owners))
