import uuid

from sqlalchemy.orm import Session

from app.core.correlation import correlation_id
from app.core.db import set_context
from app.models.tables import AuditLog


def record(
    db: Session,
    action: str,
    *,
    tenant_id: uuid.UUID | None = None,
    actor_type: str = "user",
    actor_id: uuid.UUID | None = None,
    resource_type: str | None = None,
    resource_id: uuid.UUID | None = None,
    detail: dict | None = None,
) -> None:
    """Add an audit row. The caller commits. Never put secrets or addresses in `detail`."""
    if tenant_id is not None:
        set_context(db, tenant_id=tenant_id)
    db.add(
        AuditLog(
            tenant_id=tenant_id,
            actor_type=actor_type,
            actor_id=actor_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            correlation_id=correlation_id() or None,
            detail=detail or {},
        )
    )
    db.flush()
