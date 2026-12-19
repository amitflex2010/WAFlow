# Set up the assistant

1. In `.env` set `OPENAI_API_KEY` and `LLM_MODEL` (a model that supports structured outputs), then
   `docker compose up -d --wait`. Customer messages are sent to OpenAI from this point.
2. There is no screen yet. As the owner or an admin, use the API (`/api/v1/agents`):

| Step | Request |
|---|---|
| Create | `POST /agents` `{"name", "system_prompt", "policy": {"business_facts"}}` |
| Try it | `POST /agents/{id}/test` `{"message"}`: nothing is sent to anyone |
| Go live | `POST /agents/{id}/activate` `{}` |
| Change | `PATCH /agents/{id}`, try the new version, then activate again |
| Switch off | `PATCH /agents/{id}` `{"status": "inactive"}` |

**What goes where:** `system_prompt` says how to behave. `policy.business_facts` (up to 8000 characters) is the
information it answers from. Put information in the facts: a reply that quotes a long stretch of the instructions is
treated as a leak and handed to a person.

**When it does not answer:** non-text messages, `stop`/`start`, opted-out contacts, contacts without a number,
messages over 15 minutes old, and conversations a person holds. `POST /conversations/{id}/resume-ai` hands one back.

**When it fails:** the customer gets `fallback_message`, the conversation waits for a person, and the reason is on the
run (`GET /api/v1/platform/queue` counts them). `llm_quota` or `llm_unauthorized` from the test route means the key or
billing needs attention.
