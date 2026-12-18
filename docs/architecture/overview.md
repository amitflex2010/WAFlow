# Architecture overview

A modular monolith (blueprint section 3.2). Today:

```text
browser -> web (Vite) -> api (FastAPI) -> PostgreSQL
                                       -> Redis <- worker (Celery, with Beat)
```

`migrate` runs once per start, as the schema owner, before `api` and `worker`.
WhatsApp webhooks, the AI runtime and n8n arrive in later sprints.
