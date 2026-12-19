from fastapi import APIRouter, Depends

from app.api.deps import require
from app.core.context import TenantContext
from app.schemas.billing import Billing
from app.services import billing

router = APIRouter(prefix="/api/v1/billing", tags=["billing"])


@router.get("", response_model=Billing)
def current(context: TenantContext = Depends(require("billing.read"))):
    return billing.summary(context)
