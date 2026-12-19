# Set up the assistant

The platform needs `LLM_MODEL` in `.env` (a model that supports structured outputs) and, unless every tenant brings
its own key, `OPENAI_API_KEY`; then `docker compose up -d --wait`. `EMBEDDING_MODEL` is optional.
Customer messages and document text are sent to OpenAI.

The tenant's owner or admin does the rest on the home screen:

1. **Documents:** upload PDF, Word (.docx), text or CSV files, and wait for **Ready**. Limits: 10 MB a file, 50 files,
   100 MB in all. A scanned PDF (pictures of pages) cannot be read.
2. **Assistant:** say how it should behave, add any short facts, **Save**, then **Try a question**. The answer lists the
   documents it was given. Nothing is sent on WhatsApp.
3. **Switch on.** After a later change, **Publish changes** puts it live. Documents apply as soon as they are ready.
4. **OpenAI key** (optional): a tenant's own key replaces the shared one. If it stops working, customers get the
   fallback message and the screen says why; the shared key is not used instead.

**What goes where:** information goes in documents or extra facts. "How it should behave" is for tone and rules: a
reply that quotes a long stretch of it is treated as a leak and handed to a person.

**When it does not answer:** non-text messages, `stop`/`start`, opted-out contacts, contacts without a number,
messages over 15 minutes old, and conversations a person holds. `POST /conversations/{id}/resume-ai` hands one back.

**When it fails:** the customer gets `fallback_message`, the conversation waits for a person, and the reason is on the
run (`GET /api/v1/platform/queue` counts them). `llm_quota` or `llm_unauthorized` when trying a question means the key
or billing needs attention.

**A document that stays "Reading…" or fails:** `docker compose logs worker`. Fix the cause, then **Index again**.
