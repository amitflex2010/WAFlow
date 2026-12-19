"""Turn an uploaded file into searchable pieces. No transaction is open while reading or embedding."""

import logging
import uuid
from datetime import UTC, datetime

from celery.exceptions import SoftTimeLimitExceeded
from sqlalchemy import delete, select

from app.core.context import TenantContext, tenant_session
from app.integrations import storage
from app.integrations.llm.base import Embedded, LLMError
from app.models.tables import Document, DocumentChunk, LlmUsage
from app.services import audit, extraction, model_keys
from app.workers import queue, retry

logger = logging.getLogger("app.ingestion")

MAX_ATTEMPTS = 3

_REASONS = {
    "unauthorized": "The model provider refused the key. Check the OpenAI key, then index again.",
    "quota": "The model key has no credit left. Add credit, then index again.",
    "not_configured": "No model key is set up.",
}


def _locked(context: TenantContext, document_id: uuid.UUID) -> Document | None:
    return context.db.scalar(
        select(Document).where(Document.tenant_id == context.tenant_id, Document.id == document_id).with_for_update()
    )


def _fail(document: Document, message: str) -> None:
    document.processing_status, document.error_message = "failed", message[:500]


def _usage(context: TenantContext, document_id: uuid.UUID, attempt: int, key_source: str, result) -> None:
    failed = isinstance(result, LLMError)
    context.db.add(
        LlmUsage(
            tenant_id=context.tenant_id,
            kind="embedding",
            document_id=document_id,
            attempt=attempt,
            key_source=key_source,
            provider="openai",
            model="embedding" if failed else result.model,
            input_tokens=result.input_tokens,
            output_tokens=0,
            latency_ms=result.latency_ms,
            error_code=result.code if failed else None,
        )
    )


def ingest(tenant_id: uuid.UUID, document_id: uuid.UUID) -> None:
    with tenant_session(tenant_id, "worker") as context:
        document = _locked(context, document_id)
        if document is None or document.processing_status != "processing":
            return
        if document.attempts >= MAX_ATTEMPTS:  # earlier attempts died without saying why
            _fail(document, "The file could not be processed. Try a smaller or simpler file.")
            context.db.commit()
            return
        document.attempts += 1
        document.updated_at = datetime.now(UTC)
        attempt, key, mime = document.attempts, document.object_key, document.mime_type
        llm, key_source = model_keys.provider(context)
        context.db.commit()

    pieces: list[str] = []
    embedded: Embedded | None = None
    error: Exception | None = None
    try:
        pieces = extraction.chunks(extraction.text_of(mime, storage.read(key)))
        embedded = llm.create_embeddings(pieces)
    except (Exception, SoftTimeLimitExceeded) as caught:
        error = caught

    wait = None
    with tenant_session(tenant_id, "worker") as context:
        call = error if isinstance(error, LLMError) else embedded
        if call is not None:
            _usage(context, document_id, attempt, key_source, call)
            model_keys.note(context, key_source, error.code if isinstance(error, LLMError) else None)
        document = _locked(context, document_id)
        # Deleted, or someone asked for it again meanwhile: this result is no longer wanted.
        if document is not None and document.attempts == attempt and document.processing_status == "processing":
            if embedded is not None:
                context.db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document_id))
                context.db.add_all(
                    DocumentChunk(
                        tenant_id=tenant_id, document_id=document_id, chunk_index=i, content=piece, embedding=vector
                    )
                    for i, (piece, vector) in enumerate(zip(pieces, embedded.vectors, strict=True))
                )
                document.processing_status, document.error_message = "ready", None
                document.embedding_model, document.processed_at = embedded.model, datetime.now(UTC)
                audit.by(context, "document.indexed", "document", document_id, pieces=len(pieces))
            elif isinstance(error, extraction.Unreadable):
                _fail(document, str(error))
            elif isinstance(error, LLMError) and error.retryable and attempt < MAX_ATTEMPTS:
                wait = retry.backoff(attempt)
            elif isinstance(error, LLMError):
                _fail(
                    document, _REASONS.get(error.code, "The model provider did not accept the file. Try again later.")
                )
            else:
                logger.warning("document %s failed (%s)", document_id, type(error).__name__)
                _fail(document, "The file could not be processed.")
        context.db.commit()
    if wait is not None:
        queue.publish("documents.ingest", document_id, tenant_id, countdown=wait)
