import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_platform_admin
from app.core.context import TenantContext
from app.core.correlation import correlation_id
from app.core.db import get_db, set_context
from app.core.errors import ApiError
from app.models.tables import SubscriptionPlan, Tenant
from app.schemas.billing import Billing, NewPlan, PaymentIn, PaymentOut, PlanOut, PlanPatch
from app.schemas.operations import FailedJob, Health, Usage
from app.schemas.platform import CreatedTenant, NewTenant, TemporaryPassword, TenantDetail, WhatsAppIn
from app.schemas.tenant import TenantOut
from app.services import audit, billing, operations, provisioning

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
    return operations.queue_counts(db)


@router.delete("/tenants/{tenant_id}/whatsapp", status_code=204)
def disconnect_whatsapp(
    tenant_id: uuid.UUID, admin: uuid.UUID = Depends(require_platform_admin), db: Session = Depends(get_db)
):
    provisioning.tenant_or_404(db, tenant_id)
    provisioning.disconnect(db, admin, tenant_id)


@router.get("/usage", response_model=Usage)
def usage(
    days: int = Query(30, ge=1, le=365),
    admin: uuid.UUID = Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    return operations.usage(db, days)


@router.get("/jobs/failed", response_model=list[FailedJob])
def failed_jobs(
    days: int = Query(30, ge=1, le=365),
    limit: int = Query(100, ge=1, le=500),
    admin: uuid.UUID = Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    return operations.failed_jobs(db, days, limit)


@router.get("/health", response_model=Health)
def health(admin: uuid.UUID = Depends(require_platform_admin), db: Session = Depends(get_db)):
    return operations.health(db)


def _business(db: Session, admin: uuid.UUID, tenant_id: uuid.UUID) -> TenantContext:
    """The super admin working inside one business."""
    provisioning.tenant_or_404(db, tenant_id)
    set_context(db, tenant_id=tenant_id)
    return TenantContext(db, tenant_id, "user", admin, correlation_id())


@router.get("/plans", response_model=list[PlanOut])
def list_plans(admin: uuid.UUID = Depends(require_platform_admin), db: Session = Depends(get_db)):
    plans = db.scalars(select(SubscriptionPlan).order_by(SubscriptionPlan.price_minor_units, SubscriptionPlan.code))
    return [billing.plan_out(plan) for plan in plans]


@router.post("/plans", status_code=201, response_model=PlanOut)
def create_plan(body: NewPlan, admin: uuid.UUID = Depends(require_platform_admin), db: Session = Depends(get_db)):
    if db.scalar(select(SubscriptionPlan.id).where(SubscriptionPlan.code == body.code)):
        raise ApiError(409, "code_taken", "A plan with this code already exists.")
    limits = body.model_dump(include={"included_ai_conversations", "max_agents"}, exclude_none=True)
    plan = SubscriptionPlan(
        id=uuid.uuid4(), code=body.code, name=body.name, price_minor_units=body.price_minor_units, entitlements=limits
    )
    db.add(plan)
    audit.record(db, "platform.plan_created", actor_id=admin, resource_type="plan", resource_id=plan.id)
    db.commit()
    return billing.plan_out(plan)


@router.patch("/plans/{plan_id}", response_model=PlanOut)
def change_plan(
    plan_id: uuid.UUID,
    body: PlanPatch,
    admin: uuid.UUID = Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    plan = db.get(SubscriptionPlan, plan_id)
    if plan is None:
        raise ApiError(404, "not_found", "No such plan.")
    sent = body.model_dump(exclude_unset=True)
    for field in ("name", "price_minor_units", "active"):
        if sent.get(field) is not None:
            setattr(plan, field, sent[field])
    entitlements = dict(plan.entitlements)
    for limit in ("included_ai_conversations", "max_agents"):
        if limit not in sent:
            continue
        if sent[limit] is None:  # sent as null: no limit
            entitlements.pop(limit, None)
        else:
            entitlements[limit] = sent[limit]
    plan.entitlements = entitlements
    audit.record(db, "platform.plan_changed", actor_id=admin, resource_type="plan", resource_id=plan.id, detail=sent)
    db.commit()
    return billing.plan_out(plan)


@router.get("/tenants/{tenant_id}/billing", response_model=Billing)
def tenant_billing(
    tenant_id: uuid.UUID, admin: uuid.UUID = Depends(require_platform_admin), db: Session = Depends(get_db)
):
    return billing.summary(_business(db, admin, tenant_id))


@router.post("/tenants/{tenant_id}/payments", status_code=201, response_model=PaymentOut)
def record_payment(
    tenant_id: uuid.UUID,
    body: PaymentIn,
    admin: uuid.UUID = Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    return billing.record_payment(_business(db, admin, tenant_id), body)


@router.post("/tenants/{tenant_id}/payments/{payment_id}/refund", status_code=204)
def refund_payment(
    tenant_id: uuid.UUID,
    payment_id: uuid.UUID,
    admin: uuid.UUID = Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    billing.refund(_business(db, admin, tenant_id), payment_id)


@router.post("/tenants/{tenant_id}/subscription/cancel", status_code=204)
def cancel_subscription(
    tenant_id: uuid.UUID, admin: uuid.UUID = Depends(require_platform_admin), db: Session = Depends(get_db)
):
    billing.cancel(_business(db, admin, tenant_id))
