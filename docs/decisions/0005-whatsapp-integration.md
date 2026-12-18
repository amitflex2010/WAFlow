# 0005: WhatsApp through one adapter, assisted onboarding first

**Status:** accepted (Sprint 3)

**Context:** Each business uses its own number on Meta's official Cloud API. Embedded Signup needs Meta approval
that we do not have yet.

**Decision:**
- Only `app/integrations/meta_whatsapp` calls Meta. The API version and base URL are settings.
- Pilots are connected by an operator with a command. The token is checked with Meta, encrypted, and referenced
  from `whatsapp_accounts`; no API accepts a token from a browser.
- A webhook finds its tenant only through `whatsapp_tenant(phone_number_id)`.
- Meta's error text is never passed on or logged, only its code.

**Embedded Signup boundary:** it will add `POST /whatsapp/connect/session` and `/callback`, exchange Meta's code for a
token on the server, and then call the same `services.whatsapp.connect`. Nothing else changes.

**Consequences:** The local secret store depends on `ENCRYPTION_KEY`; production uses a secrets manager (Sprint 12).
Events are stored but not processed until Sprint 4. Consent, opt-out and message history also arrive there.
