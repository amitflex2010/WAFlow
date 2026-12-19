from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, StringConstraints

from app.api.deps import require
from app.core.context import TenantContext
from app.services import model_keys

router = APIRouter(prefix="/api/v1/llm-key", tags=["model key"])


class KeyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^\S{8,300}$")]


class KeyStatus(BaseModel):
    """The key itself is never sent back."""

    own_key: bool
    last4: str | None
    last_error: str | None


@router.get("", response_model=KeyStatus)
def get_key(context: TenantContext = Depends(require("agents.manage"))):
    return model_keys.status(context)


@router.put("", response_model=KeyStatus)
def save_key(body: KeyIn, context: TenantContext = Depends(require("agents.manage"))):
    model_keys.save(context, body.key)
    return model_keys.status(context)


@router.delete("", status_code=204)
def remove_key(context: TenantContext = Depends(require("agents.manage"))):
    model_keys.remove(context)
