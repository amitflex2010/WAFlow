import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, StringConstraints
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.api.deps import require_platform_admin
from app.core.db import get_db
from app.core.errors import ApiError
from app.models.tables import Tenant
from app.schemas.platform import CreatedTenant, NewTenant, TemporaryPassword, TenantDetail, WhatsAppIn
from app.schemas.tenant import TenantOut
from app.services import audit, provisioning

router = APIRouter(prefix="/api/v1/platform", tags=["platform"])


class StatusChange(BaseModel):
    status: Literal["pending", "active", "suspended", "cancelled", "deleted"]
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


@router.get("/tenants", response_model=list[TenantDetail])
def list_tenants(admin: uuid.UUID = Depends(require_platform_admin), db: Session = Depends(get_db)):
    tenants = list(db.scalars(select(Tenant).order_by(Tenant.created_at)))
    return [provisioning.detail(db, tenant) for tenant in tenants]


@router.post("/tenants", status_code=201, response_model=CreatedTenant)
def create_tenant(body: NewTenant, admin: uuid.UUID = Depends(require_platform_admin), db: Session = Depends(get_db)):
    tenant = provisioning.create(db, admin, body)
    problem = None
    if body.whatsapp:
        # The tenant stays if Meta says no: the number is corrected on the same tenant.
        try:
            provisioning.connect(db, admin, tenant.id, body.whatsapp)
        except ApiError as error:
            problem = error.message
    return CreatedTenant(**provisioning.detail(db, tenant).model_dump(), whatsapp_error=problem)


@router.get("/tenants/{tenant_id}", response_model=TenantDetail)
def get_tenant(tenant_id: uuid.UUID, admin: uuid.UUID = Depends(require_platform_admin), db: Session = Depends(get_db)):
    return provisioning.detail(db, provisioning.tenant_or_404(db, tenant_id))


@router.put("/tenants/{tenant_id}/whatsapp", response_model=TenantDetail)
def connect_whatsapp(
    tenant_id: uuid.UUID,
    body: WhatsAppIn,
    admin: uuid.UUID = Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    provisioning.tenant_or_404(db, tenant_id)
    provisioning.connect(db, admin, tenant_id, body)
    return provisioning.detail(db, provisioning.tenant_or_404(db, tenant_id))


@router.post("/tenants/{tenant_id}/admin-password", status_code=204)
def reset_admin_password(
    tenant_id: uuid.UUID,
    body: TemporaryPassword,
    admin: uuid.UUID = Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    provisioning.reset_admin_password(db, admin, tenant_id, body.password)


@router.patch("/tenants/{tenant_id}/status", response_model=TenantOut)
def change_status(
    tenant_id: uuid.UUID,
    body: StatusChange,
    admin: uuid.UUID = Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    tenant = provisioning.tenant_or_404(db, tenant_id)
    before, tenant.status = tenant.status, body.status
    audit.record(
        db,
        "platform.tenant_status_changed",
        tenant_id=tenant.id,
        actor_id=admin,
        resource_type="tenant",
        resource_id=tenant.id,
        detail={"before": before, "after": body.status, "reason": body.reason},
    )
    db.commit()
    return tenant


@router.get("/queue")
def queue_status(admin: uuid.UUID = Depends(require_platform_admin), db: Session = Depends(get_db)):
    """How much work is in each state, across all businesses. Counts only."""
    counts: dict[str, dict[str, int]] = {"events": {}, "outbound": {}}
    for row in db.execute(text("select name, status, total from queue_metrics()")):
        counts[row.name][row.status] = row.total
    return counts
