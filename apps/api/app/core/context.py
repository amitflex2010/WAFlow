"""Who is acting, and for which tenant. Services and repositories take this, never a bare tenant id."""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app.core.correlation import correlation_id
from app.core.db import SessionLocal, set_context


@dataclass(frozen=True)
class TenantContext:
    db: Session
    tenant_id: uuid.UUID
    actor_type: str  # user, system, webhook, worker
    actor_id: uuid.UUID | None = None
    correlation_id: str = ""
    role: str | None = None
    permissions: frozenset[str] = field(default_factory=frozenset)


@contextmanager
def tenant_session(tenant_id: uuid.UUID, actor_type: str, actor_id: uuid.UUID | None = None) -> Iterator[TenantContext]:
    """For work outside a request, such as a queued job."""
    with SessionLocal() as db:
        set_context(db, tenant_id=tenant_id)
        yield TenantContext(db, tenant_id, actor_type, actor_id, correlation_id())
