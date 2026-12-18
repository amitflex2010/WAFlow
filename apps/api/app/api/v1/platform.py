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
from app.schemas.tenant import TenantOut
from app.services import audit

router = APIRouter(prefix="/api/v1/platform", tags=["platform"])


class StatusChange(BaseModel):
    status: Literal["pending", "active", "suspended", "cancelled", "deleted"]
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


def _tenant(db: Session, tenant_id: uuid.UUID) -> Tenant:
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise ApiError(404, "not_found", "No such business.")
    return tenant


@router.get("/tenants", response_model=list[TenantOut])
def list_tenants(admin: uuid.UUID = Depends(require_platform_admin), db: Session = Depends(get_db)):
    return list(db.scalars(select(Tenant).order_by(Tenant.created_at)))


@router.get("/tenants/{tenant_id}", response_model=TenantOut)
def get_tenant(tenant_id: uuid.UUID, admin: uuid.UUID = Depends(require_platform_admin), db: Session = Depends(get_db)):
    return _tenant(db, tenant_id)


@router.patch("/tenants/{tenant_id}/status", response_model=TenantOut)
def change_status(
    tenant_id: uuid.UUID,
    body: StatusChange,
    admin: uuid.UUID = Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    tenant = _tenant(db, tenant_id)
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
