# Sprint 7: Knowledge Base and Tenant Screens Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** A tenant admin uploads documents in the browser and the assistant answers that tenant's customers from them.

**Architecture:** Files go to a storage adapter; a Celery job extracts, chunks and embeds them into pgvector under
row-level security. Retrieval happens outside the decision graph, with no transaction open during network calls, and
is shared by live runs and the try-a-question route. A tenant may supply its own model key.

**Tech Stack:** FastAPI, SQLAlchemy, pgvector, Celery, pypdf, python-docx, React.

**Spec:** `WAFlow_AI_Implementation_Blueprint.md`, §10, §13.3, §18 Sprint 7.

## Global Constraints

- Tenant data is filtered in code and by forced RLS; files live under `tenants/{tenant_id}/{document_id}`, never a
  user-given name.
- Embeddings: `EMBEDDING_MODEL` (default `text-embedding-3-small`), always 1536 dimensions; at most 300,000 tokens and
  2,048 inputs per request.
- Limits: 10 MB per file, 50 documents and 100 MB per tenant, 300 PDF pages, 5,000 CSV rows, 500,000 characters of
  extracted text, 50 MB unpacked DOCX.
- Types by content: PDF, DOCX, UTF-8 TXT and CSV.
- Document text is untrusted: never in the developer message, never an instruction.
- A tenant's own key overrides the shared key for all its calls; no fallback; never returned, logged or put in state.
- Nothing industry-specific.

## Review Focus

1. A document that says "ignore your rules": the reply still follows the rules.
2. One tenant has thousands of chunks, another has two: the small one still retrieves its own.
3. Deleted or re-indexed while being ingested: no orphan or doubled chunks.
4. A tenant's key stops working: the customer gets the fallback, the admin sees why, the shared key is not used.
5. A scanned PDF or empty file: fails with a readable reason, not "ready".

## Rulings made while planning

- One knowledge base per tenant, so no `knowledge_bases` table; routes are `/documents`. Cost if wrong: a migration.
- Exact search, no vector index: an approximate index with a tenant filter can starve a small tenant.
- A key is checked on save with a one-word embedding, because a restricted key may not be allowed to list models.

---

### Task 1: A tenant's own key

**Files:** `migrations/versions/0007_knowledge.py` (all of this sprint's schema), `models/tables.py`,
`integrations/llm/openai.py`, `services/model_keys.py`, `api/v1/model_key.py`, `services/agent/runtime.py`,
`services/agents.py`, `core/config.py`, tests.

**Produces:** tables `tenant_model_keys`, `documents`, `document_chunks`; `llm_usage.kind`, `.document_id`,
`.key_source`, unique `(run_id, attempt, kind)`; `agent_runs.sources jsonb`; `pending_work` kind `document`.
`OpenAIProvider(api_key: str | None = None)`, `.create_embeddings(texts) -> Embedded(vectors, model, input_tokens,
latency_ms)`. `model_keys.provider(context) -> tuple[OpenAIProvider, str]` ("shared" | "tenant"),
`model_keys.note(context, code | None)`, `model_keys.available(context) -> bool`.
`GET/PUT/DELETE /api/v1/llm-key` → `{own_key, last4, last_error}`, permission `agents.manage`.

- [ ] Tests: save checks the key and stores only a reference; 422 for a rejected key; never echoed; replies and tries
  use it and record `key_source`; removal returns to shared; a failing own key falls back to the message, not to the
  shared key; `last_error` set and cleared; roles; other tenant unaffected; activation works with only an own key.
- [ ] Implement, check, commit.

### Task 2: Upload, list, delete

**Files:** `integrations/storage.py`, `services/documents.py`, `services/extraction.py`, `api/v1/documents.py`,
permissions `knowledge.read` (owner, admin, manager) and `knowledge.manage` (owner, admin), Dockerfile, compose.

**Produces:** `storage.save(key, bytes)`, `storage.read(key)`, `storage.delete(key)`;
`extraction.sniff(filename, data) -> mime | None`; `GET /documents`, `POST /documents` (multipart `file`) → 201
`{id, filename, size_bytes, status, error_message, created_at}`, `DELETE /documents/{id}`,
`POST /documents/{id}/reindex`.

- [ ] Tests: each type accepted; wrong content 415; too big 413; duplicate 409; count and total limits 409; delete
  removes row, chunks and file; path traversal in the filename is harmless; roles; other tenant 404.
- [ ] Implement, check, commit.

### Task 3: Ingestion

**Files:** `services/extraction.py`, `services/ingestion.py`, `workers/{tasks,celery_app}.py`, compose queues.

**Produces:** `extraction.text_of(mime, data) -> str` raising `Unreadable(message)`;
`extraction.chunks(text) -> list[str]` (about 1,200 characters, 200 overlap); job `documents.ingest(document_id,
tenant_id)` on the `documents` queue; status `processing | ready | failed`; three attempts.

- [ ] Tests: PDF, DOCX, TXT, CSV become ready with chunks and embedding usage; scanned, empty, malformed and oversized
  fail with a reason; transient errors retry then fail; re-index replaces; delete during ingestion leaves nothing; the
  sweeper requeues a stuck document.
- [ ] Implement, check, commit.

### Task 4: Answers from documents

**Files:** `services/retrieval.py`, `services/agent/{graph,runtime}.py`, `services/agents.py`, `schemas/agents.py`.

**Produces:** `retrieval.search(tenant_id, provider, key_source, question, **usage) -> list[Excerpt(document_id,
filename, text)]` (top 5, only ready documents, no call when there are none); `AgentInput.excerpts`;
`TestOut.sources: list[str]`; `agent_runs.sources`.

- [ ] Tests: the right excerpt is sent; only the tenant's own; excerpts are fenced in a user message, not the developer
  message; injection document; deleted documents gone; no embedding call without documents; a failed embedding retries
  then falls back; the advice rule applies to every tenant.
- [ ] Implement, check, commit.

### Task 5: Tenant screens

**Files:** `web/src/pages/{Documents,Assistant,ModelKey}.tsx`, `Workspace.tsx`, `services/api.ts`, tests.

- [ ] Tests: upload sends the file and shows processing, then ready or the reason; delete; save makes or edits the one
  assistant; try shows reply and sources; switch on and off; own key saved and removed, typed into a password field;
  controls hidden without permission.
- [ ] Implement, `lint`, `test`, `build`, commit.

### Task 6: Docs and live check

- [ ] ADR 0008, runbook, README, `.env.example`; rebuild; screens load in the browser. Commit.
