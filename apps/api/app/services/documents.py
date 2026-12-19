"""A tenant's uploaded documents: adding, listing, removing, and asking for them to be read again."""

import hashlib
import re
import uuid

from sqlalchemy import func, select

from app.core.context import TenantContext
from app.core.errors import ApiError
from app.integrations import storage
from app.models.tables import Document, Tenant
from app.schemas.documents import DocumentOut
from app.services import audit, extraction
from app.workers import queue

MAX_BYTES = 10 * 1024 * 1024
MAX_TOTAL_BYTES = 100 * 1024 * 1024
MAX_DOCUMENTS = 50


def too_large() -> ApiError:
    return ApiError(413, "file_too_large", "A file may be at most 10 MB.")


def out(document: Document) -> DocumentOut:
    return DocumentOut(
        id=document.id,
        filename=document.filename,
        size_bytes=document.size_bytes,
        status=document.processing_status,
        error_message=document.error_message,
        created_at=document.created_at,
    )


def listing(context: TenantContext) -> list[DocumentOut]:
    query = select(Document).where(Document.tenant_id == context.tenant_id)
    return [out(d) for d in context.db.scalars(query.order_by(Document.created_at, Document.id))]


def _get(context: TenantContext, document_id: uuid.UUID) -> Document:
    document = context.db.scalar(
        select(Document).where(Document.tenant_id == context.tenant_id, Document.id == document_id).with_for_update()
    )
    if document is None:
        raise ApiError(404, "not_found", "No such document.")
    return document


def _safe_name(filename: str) -> str:
    """For showing only: the file is stored under its id."""
    name = re.sub(r"[\x00-\x1f\x7f]", "", filename.replace("\\", "/").rsplit("/", 1)[-1]).strip()
    return name[-255:] or "document"


def add(context: TenantContext, filename: str, data: bytes) -> DocumentOut:
    if len(data) > MAX_BYTES:
        raise too_large()
    if not data:
        raise ApiError(422, "empty_file", "The file is empty.")
    name = _safe_name(filename)
    mime = extraction.sniff(name, data)
    if mime is None:
        raise ApiError(415, "unsupported_type", "Upload a PDF, Word (.docx), text or CSV file. Text must be UTF-8.")

    # One upload at a time per tenant, so two cannot both pass the limits.
    context.db.execute(select(Tenant.id).where(Tenant.id == context.tenant_id).with_for_update())
    digest = hashlib.sha256(data).hexdigest()
    mine = Document.tenant_id == context.tenant_id
    if context.db.scalar(select(Document.id).where(mine, Document.sha256 == digest)):
        raise ApiError(409, "already_uploaded", "This file is already in your documents.")
    count, total = context.db.execute(
        select(func.count(), func.coalesce(func.sum(Document.size_bytes), 0)).where(mine)
    ).one()
    if count >= MAX_DOCUMENTS or total + len(data) > MAX_TOTAL_BYTES:
        raise ApiError(409, "knowledge_full", "Your document limit is reached. Delete one first.")

    document_id = uuid.uuid4()
    key = f"tenants/{context.tenant_id}/{document_id}"
    document = Document(
        id=document_id,
        tenant_id=context.tenant_id,
        filename=name,
        object_key=key,
        mime_type=mime,
        size_bytes=len(data),
        sha256=digest,
        created_by=context.actor_id,
    )
    storage.save(key, data)
    try:
        context.db.add(document)
        context.db.flush()
        audit.by(context, "document.uploaded", "document", document_id, size=len(data), type=mime)
        context.db.commit()
    except Exception:
        storage.delete(key)
        raise
    queue.publish("documents.ingest", document_id, context.tenant_id)
    return out(document)


def remove(context: TenantContext, document_id: uuid.UUID) -> None:
    document = _get(context, document_id)
    key = document.object_key
    context.db.delete(document)  # its pieces go with it
    audit.by(context, "document.deleted", "document", document_id)
    context.db.commit()
    storage.delete(key)


def reindex(context: TenantContext, document_id: uuid.UUID) -> DocumentOut:
    document = _get(context, document_id)
    document.processing_status, document.error_message, document.attempts = "processing", None, 0
    audit.by(context, "document.reindexed", "document", document_id)
    context.db.commit()
    queue.publish("documents.ingest", document_id, context.tenant_id)
    return out(document)
