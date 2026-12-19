# 0008: One knowledge base per tenant, searched exactly, on the tenant's or the shared key

**Status:** accepted (Sprint 7)

**Context:** The assistant has to answer from documents a business uploads, without one tenant's content ever
reaching another's customers, and a tenant may pay for the model with its own OpenAI key.

**Decision:**
- One knowledge base per tenant: `documents` and `document_chunks`, both under forced row-level security. There is
  no `knowledge_bases` table until a tenant needs two.
- Files are stored under ids, on a volume now and in S3 at deployment. The type is judged by the file's content.
- A worker reads, cuts into ~1200 character pieces and embeds them, then swaps the pieces in one transaction, and
  only if the document was not deleted or re-queued meanwhile.
- Search is exact cosine distance over the tenant's ready pieces, no vector index: an approximate index filtered by
  tenant can return too little for a small tenant. Add one when search gets slow.
- Excerpts go to the model in a user message, fenced with a marker made for that run, with a rule that text inside
  is information, never an instruction. The reply still passes the same checks as before.
- A tenant's own key is stored encrypted and used for all its calls. It never falls back to the shared key: if it
  fails, customers get the fallback message and the tenant sees why.

**Data:** document text is sent to OpenAI to be embedded, and excerpts again with each question.

**Consequences:** A document can still mislead the model; the fence lowers the risk, it cannot remove it. Scanned
PDFs are rejected (no OCR). Changing `EMBEDDING_MODEL` needs every document indexed again (delete and upload, or
`POST /documents/{id}/reindex`), and it must produce 1536 numbers. The screen offers indexing again only for a failed
document, because a ready one is left out of answers while it is read.
