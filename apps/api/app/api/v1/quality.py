"""Unanswered questions for a business; evaluation sets for the super admin."""

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import require, require_platform_admin
from app.core.context import TenantContext
from app.core.correlation import correlation_id
from app.core.db import get_db, set_context
from app.schemas.quality import CaseIn, CaseOut, Dismiss, Overrule, RunDetail, RunOut, Unanswered
from app.services import evaluation, provisioning, unanswered

knowledge = APIRouter(prefix="/api/v1/knowledge", tags=["knowledge"])
evals = APIRouter(prefix="/api/v1/platform/tenants/{tenant_id}/evals", tags=["platform"])


@knowledge.get("/unanswered", response_model=list[Unanswered])
def list_unanswered(context: TenantContext = Depends(require("knowledge.read"))):
    return unanswered.listing(context)


@knowledge.post("/unanswered/dismiss", status_code=204)
def dismiss(body: Dismiss, context: TenantContext = Depends(require("knowledge.manage"))):
    unanswered.dismiss(context, body.question)


def business(
    tenant_id: uuid.UUID, admin: uuid.UUID = Depends(require_platform_admin), db: Session = Depends(get_db)
) -> TenantContext:
    """The super admin working inside one business."""
    provisioning.tenant_or_404(db, tenant_id)
    set_context(db, tenant_id=tenant_id)
    return TenantContext(db, tenant_id, "user", admin, correlation_id())


@evals.get("/cases", response_model=list[CaseOut])
def list_cases(context: TenantContext = Depends(business)):
    return evaluation.cases(context)


@evals.post("/cases", status_code=201, response_model=CaseOut)
def add_case(body: CaseIn, context: TenantContext = Depends(business)):
    return CaseOut.model_validate(evaluation.add_case(context, body))


@evals.delete("/cases/{case_id}", status_code=204)
def delete_case(case_id: uuid.UUID, context: TenantContext = Depends(business)):
    evaluation.delete_case(context, case_id)


@evals.get("/runs", response_model=list[RunOut])
def list_runs(context: TenantContext = Depends(business)):
    return evaluation.runs(context)


@evals.post("/runs", status_code=201, response_model=RunOut)
def start_run(context: TenantContext = Depends(business)):
    return evaluation.start(context)


@evals.get("/runs/{run_id}", response_model=RunDetail)
def get_run(run_id: uuid.UUID, context: TenantContext = Depends(business)):
    return evaluation.detail(context, run_id)


@evals.put("/runs/{run_id}/results/{result_id}/verdict", status_code=204)
def overrule(run_id: uuid.UUID, result_id: uuid.UUID, body: Overrule, context: TenantContext = Depends(business)):
    evaluation.overrule(context, run_id, result_id, body.verdict)
