"""The business's own records: profile, settings, invitations and audit trail."""

import uuid

from sqlalchemy import func, select

from app.core.context import TenantContext
from app.models.tables import AuditLog, EmailToken, Tenant, TenantSetting
from app.services.tokens import INVITATION


def get_tenant(context: TenantContext) -> Tenant:
    return context.db.get_one(Tenant, context.tenant_id)


def settings_of(context: TenantContext) -> dict[str, TenantSetting]:
    rows = context.db.scalars(select(TenantSetting).where(TenantSetting.tenant_id == context.tenant_id))
    return {row.setting_key: row for row in rows}


def _pending(context: TenantContext):
    # email_tokens has no row-level security, so the tenant filter here is what isolates it.
    return select(EmailToken).where(
        EmailToken.tenant_id == context.tenant_id,
        EmailToken.purpose == INVITATION,
        EmailToken.used_at.is_(None),
        EmailToken.expires_at > func.now(),
    )


def pending_invitations(context: TenantContext) -> list[EmailToken]:
    return list(context.db.scalars(_pending(context).order_by(EmailToken.created_at)))


def pending_invitation(context: TenantContext, invitation_id: uuid.UUID) -> EmailToken | None:
    return context.db.scalar(_pending(context).where(EmailToken.id == invitation_id))


def recent_audit_logs(context: TenantContext, limit: int = 100) -> list[AuditLog]:
    return list(
        context.db.scalars(
            select(AuditLog)
            .where(AuditLog.tenant_id == context.tenant_id)
            .order_by(AuditLog.created_at.desc())
            .limit(limit)
        )
    )
