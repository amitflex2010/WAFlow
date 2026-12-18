from typing import Any

from app.core.context import TenantContext
from app.models.tables import Tenant, TenantSetting
from app.repositories import tenant as repository
from app.services import audit


def update(context: TenantContext, changes: dict[str, str]) -> Tenant:
    tenant = repository.get_tenant(context)
    for field, value in changes.items():
        setattr(tenant, field, value)
    audit.by(context, "tenant.updated", "tenant", tenant.id, fields=sorted(changes))
    context.db.commit()
    return tenant


def put_settings(context: TenantContext, values: dict[str, Any]) -> None:
    """Add or replace the given keys; other keys stay."""
    existing = repository.settings_of(context)
    for key, value in values.items():
        if key in existing:
            existing[key].setting_value = value
        else:
            context.db.add(TenantSetting(tenant_id=context.tenant_id, setting_key=key, setting_value=value))
    audit.by(context, "tenant.settings_updated", "tenant", context.tenant_id, keys=sorted(values))
    context.db.commit()
