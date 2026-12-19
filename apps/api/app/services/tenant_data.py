"""Give a business its data, or remove it. Run from the command line by the operator."""

import uuid

from sqlalchemy import create_engine, select, text

from app.core.config import settings
from app.core.context import tenant_session
from app.core.db import SessionLocal
from app.integrations import storage
from app.models.tables import Tenant
from app.services import audit

# Never exported: credentials, and tables that only hold references to them.
PRIVATE_TABLES = {"secrets", "tenant_model_keys", "email_tokens", "auth_sessions", "document_chunks"}
PRIVATE_COLUMNS = {"access_token_secret_ref", "secret_ref", "token_hash", "password_hash", "object_key"}
ENDED = ("cancelled", "deleted")


def _tenant(slug: str) -> tuple[uuid.UUID, str]:
    with SessionLocal() as db:
        tenant = db.scalar(select(Tenant).where(Tenant.slug == slug))
        if tenant is None:
            raise SystemExit(f"No business with the slug {slug}.")
        return tenant.id, tenant.status


def export(slug: str) -> dict[str, list[dict]]:
    """Every row that belongs to the business, table by table."""
    tenant_id, _ = _tenant(slug)
    out: dict[str, list[dict]] = {}
    with tenant_session(tenant_id, "system") as context:
        tables = context.db.execute(
            text(
                "select table_name from information_schema.columns"
                " where table_schema = 'public' and column_name = 'tenant_id' order by table_name"
            )
        ).scalars()
        for table in [t for t in tables if t not in PRIVATE_TABLES]:
            # The name comes from the database's own catalogue, never from the caller.
            rows = context.db.execute(text(f"select * from {table} where tenant_id = :t"), {"t": tenant_id})
            out[table] = [{k: v for k, v in row._mapping.items() if k not in PRIVATE_COLUMNS} for row in rows]
    return out


def delete(slug: str, confirm: str) -> None:
    """Remove a business that has ended, with its files. There is no undo."""
    tenant_id, status = _tenant(slug)
    if status not in ENDED:
        raise SystemExit(f"{slug} is {status}. Set it to cancelled first.")
    if confirm != slug:
        raise SystemExit(f"Deleting is permanent. Repeat the slug: --confirm {slug}")
    if not settings.owner_database_url:
        raise SystemExit("OWNER_DATABASE_URL is needed. Run this through the migrate service.")
    with tenant_session(tenant_id, "system") as context:
        files = context.db.execute(text("select object_key from documents")).scalars().all()
    engine = create_engine(settings.owner_database_url)
    with engine.begin() as connection:
        connection.execute(text("select set_config('app.tenant_id', :t, true)"), {"t": str(tenant_id)})
        connection.execute(text("delete from tenants where id = :t"), {"t": tenant_id})
    engine.dispose()
    for key in files:
        storage.delete(key)
    with SessionLocal() as db:
        audit.record(
            db,
            "platform.tenant_deleted",
            actor_type="system",
            resource_type="tenant",
            resource_id=tenant_id,
            detail={"slug": slug},
        )
        db.commit()
