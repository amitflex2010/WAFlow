"""Find the pieces of a tenant's documents closest to a question.

Exact search: an approximate index with a tenant filter can return too little for a small tenant.
No transaction is open while the question is embedded.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import select

from app.core.context import TenantContext, tenant_session
from app.integrations.llm.base import LLMError
from app.integrations.llm.openai import OpenAIProvider
from app.models.tables import Document, DocumentChunk, LlmUsage
from app.services import model_keys

TOP = 5
MAX_QUESTION = 4000


@dataclass(frozen=True)
class Excerpt:
    document_id: uuid.UUID
    filename: str
    text: str


def _searchable(tenant_id: uuid.UUID):
    return (
        select(Document.id, Document.filename, DocumentChunk.content)
        .join(DocumentChunk, DocumentChunk.document_id == Document.id)
        .where(
            Document.tenant_id == tenant_id,
            DocumentChunk.tenant_id == tenant_id,
            Document.processing_status == "ready",
        )
    )


def _usage(context: TenantContext, key_source: str, result, where: dict) -> None:
    failed = isinstance(result, LLMError)
    context.db.add(
        LlmUsage(
            tenant_id=context.tenant_id,
            kind="embedding",
            key_source=key_source,
            provider="openai",
            model="embedding" if failed else result.model,
            input_tokens=result.input_tokens,
            output_tokens=0,
            latency_ms=result.latency_ms,
            error_code=result.code if failed else None,
            **where,
        )
    )


def search(tenant_id: uuid.UUID, llm: OpenAIProvider, key_source: str, question: str, **where) -> list[Excerpt]:
    """The closest pieces, nearest first. Raises LLMError; the call is metered either way.

    `where` goes on the usage row: the run, agent and conversation it was for.
    """
    with tenant_session(tenant_id, "worker") as context:
        if context.db.execute(_searchable(tenant_id).limit(1)).first() is None:
            return []  # nothing to search, so nothing to pay for

    try:
        embedded = llm.create_embeddings([question[-MAX_QUESTION:]])
    except LLMError as error:
        with tenant_session(tenant_id, "worker") as context:
            _usage(context, key_source, error, where)
            model_keys.note(context, key_source, error.code)
            context.db.commit()
        error.metered = True
        raise

    with tenant_session(tenant_id, "worker") as context:
        _usage(context, key_source, embedded, where)
        nearest = DocumentChunk.embedding.cosine_distance(embedded.vectors[0])
        found = context.db.execute(_searchable(tenant_id).order_by(nearest, DocumentChunk.id).limit(TOP)).all()
        context.db.commit()
    return [Excerpt(row.id, row.filename, row.content) for row in found]
