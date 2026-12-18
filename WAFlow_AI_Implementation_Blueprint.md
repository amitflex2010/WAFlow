# WAFlow AI — Implementation-Ready Development Blueprint

**Document type:** Product and technical implementation blueprint  
**Version:** 1.0  
**Date:** 18 December 2026  
**Working product name:** WAFlow AI  
**Initial market:** Indian SMEs  
**Initial vertical:** Salons  
**Next verticals:** Healthcare clinics, gyms, real estate, education

---

## 1. Executive Summary

WAFlow AI is a multi-tenant SaaS platform that allows businesses to connect their own WhatsApp Business accounts, configure AI assistants, upload business knowledge, automate customer conversations, and hand conversations over to human staff when required.

The platform is built once and configured for multiple businesses. A new customer should normally be onboarded through configuration and industry templates rather than a new code deployment.

### Product outcomes

A tenant should be able to:

1. Register and create a business workspace.
2. Connect its own WhatsApp Business Account and phone number.
3. Select an industry template.
4. Configure the AI assistant's name, instructions, tone and capabilities.
5. Upload FAQs, service catalogues, policies and other reference documents.
6. Test the assistant before activating it.
7. View and respond to WhatsApp conversations.
8. Enable approved automations and business integrations.
9. View usage, performance and subscription information.

### Product principles

- Multi-tenant by design.
- Tenant data isolation enforced in both application and database layers.
- Official Meta WhatsApp Business Platform integration only.
- Configuration-driven industry templates.
- Deterministic business operations; the LLM must not invent or directly commit critical business data.
- Human handoff for uncertain, sensitive or explicitly escalated conversations.
- Asynchronous message processing.
- Usage metering for AI and messaging costs.
- Start with a modular monolith; extract services only when scale or operational needs justify it.

---

## 2. Scope and Release Strategy

### 2.1 MVP scope

The first commercial MVP supports multiple tenants and one complete industry workflow: salon enquiries and appointment requests.

| Capability | MVP requirement |
|---|---|
| Tenant registration | Create a tenant and initial owner |
| Authentication | Login, logout, password reset, access tokens |
| Tenant isolation | Tenant-scoped access and PostgreSQL RLS |
| WhatsApp | Connect one WhatsApp number per tenant |
| Webhooks | Verify, receive, persist and queue inbound events |
| Messaging | Send supported text and template messages |
| AI agent | Tenant-configured LangGraph assistant |
| Knowledge base | Upload and retrieve FAQs/documents |
| Salon workflow | Services, prices, staff, availability and booking |
| Inbox | Conversation list, message history and assignment |
| Human handoff | Pause AI and assign a conversation to staff |
| Dashboard | Basic message, conversation and booking metrics |
| Usage | Track messages, LLM tokens and workflow executions |
| Admin console | Manage tenants, plans and operational status |
| Deployment | Docker-based staging and production deployment |

### 2.2 Explicitly out of scope for MVP

- A visual drag-and-drop workflow builder.
- Autonomous medical advice, diagnosis or prescription.
- Full CRM or ERP replacement.
- Multiple WhatsApp numbers per tenant unless required by pilot customers.
- Dedicated database per tenant.
- Kubernetes deployment.
- Complex reseller hierarchy.
- Automated Meta onboarding if Embedded Signup approval and setup are not yet available; a controlled assisted onboarding flow can be used for pilots.
- Unbounded autonomous agents or unrestricted tool execution.

### 2.3 Release milestones

| Milestone | Exit condition |
|---|---|
| M1 — Platform foundation | Local stack starts and migrations run |
| M2 — Tenant isolation | Two tenants cannot access each other's records |
| M3 — WhatsApp connectivity | Inbound and outbound messages work |
| M4 — AI conversations | Tenant-specific agent answers using its configuration |
| M5 — Knowledge grounding | Responses retrieve only the tenant's approved knowledge |
| M6 — Business action | Salon availability and booking workflow works |
| M7 — Human operations | Staff can take over and return a conversation to AI |
| M8 — Commercial readiness | Usage metering, plan limits and admin operations work |
| M9 — Pilot | 3–5 pilot businesses complete acceptance testing |

---

## 3. Architecture Decisions

### 3.1 Recommended technology stack

| Layer | Technology | Notes |
|---|---|---|
| Frontend | React + TypeScript | Client and platform admin interfaces |
| UI | CSS modules or standard CSS; component library selected by team | Keep UI components reusable |
| Backend | Python + FastAPI | Modular monolith and REST APIs |
| AI orchestration | LangGraph | Stateful, bounded conversation workflows |
| LLM | OpenAI API behind a provider interface | Model can be changed by configuration |
| RAG | LangChain components + pgvector | Use PostgreSQL initially |
| Primary database | PostgreSQL | System of record |
| Cache and queue | Redis | Cache, broker and short-lived coordination |
| Background jobs | Celery workers | Webhook event and long-running job processing |
| Automation | n8n | External integrations and event-driven workflows |
| Tool interface | MCP | Standardized tool exposure where useful |
| Object storage | AWS S3 | Original documents and media |
| Payments | Razorpay | Subscription and payment lifecycle |
| WhatsApp | Meta WhatsApp Business Platform Cloud API | Official integration |
| Containers | Docker / Docker Compose | Local development and initial deployment |
| Cloud | AWS | Initial EC2 or ECS deployment |
| Monitoring | Prometheus + Grafana; structured logs | Add tracing as the system matures |
| Secrets | AWS Secrets Manager in production | Never store plaintext credentials |

### 3.2 Architectural style

Use a **modular monolith** for the initial release. Keep module boundaries explicit so that the webhook processor, AI worker or integration runner can be separated later if necessary.

Suggested runtime processes:

1. `api`: FastAPI REST API and webhook endpoints.
2. `worker`: Celery workers for inbound messages, document ingestion and scheduled jobs.
3. `scheduler`: Celery Beat or another controlled scheduler for reminders.
4. `frontend`: React application.
5. `n8n`: Integration automation, isolated from the core request path.
6. `postgres`: Primary database.
7. `redis`: Broker/cache.
8. `nginx`: Local reverse proxy if needed.

Do not run an LLM call inside the Meta webhook HTTP request. The webhook should validate, persist or durably enqueue the event, then return promptly.

### 3.3 Logical architecture

```text
Customer WhatsApp
       |
       v
Meta WhatsApp Cloud API
       |
       v
FastAPI Webhook Gateway
  - verify signature
  - identify phone_number_id
  - resolve tenant
  - deduplicate event
  - persist event
       |
       v
Redis / Celery Queue
       |
       v
Inbound Message Worker
       |
       +--> Conversation Service
       |
       +--> Tenant Configuration Service
       |
       +--> LangGraph Agent Runtime
                |
                +--> Intent / Policy Router
                +--> Tenant-scoped RAG
                +--> Approved Business Tools
                +--> Human Handoff
                +--> Response Guardrails
       |
       v
Outbound Message Queue
       |
       v
WhatsApp Cloud API
       |
       v
Customer WhatsApp
```

Supporting systems:

- React client portal and platform admin portal.
- PostgreSQL for tenant, conversation, booking, billing and usage data.
- S3 for documents and media.
- n8n for external workflow integrations.
- MCP tool servers for reusable business capabilities.
- Monitoring, audit and cost metering.

---

## 4. Multi-Tenant Design

### 4.1 Tenancy model

Use a shared application and shared PostgreSQL database with a `tenant_id` on every tenant-owned record. Enforce isolation through:

1. Tenant context derived from the authenticated user's membership for dashboard APIs.
2. Tenant context derived from the verified WhatsApp `phone_number_id` for inbound webhooks.
3. Repository methods that require a tenant context.
4. PostgreSQL Row-Level Security (RLS) on tenant-owned tables.
5. Automated cross-tenant security tests.

Never trust a `tenant_id` supplied by a browser request without verifying the user's membership.

### 4.2 Tenant context

Create a request-scoped `TenantContext` containing:

- `tenant_id`
- `actor_type` (`user`, `system`, `webhook`, `worker`)
- `actor_id`
- `correlation_id`
- permitted roles/scopes

For background jobs, include the tenant ID in the signed/validated job payload and re-establish database tenant context when the job starts.

Use a transaction-scoped PostgreSQL setting for RLS, for example `app.current_tenant_id`. Set it inside each transaction and ensure pooled connections do not retain tenant context between requests.

### 4.3 Tenant lifecycle

Tenant statuses:

- `pending`
- `active`
- `suspended`
- `cancelled`
- `deleted` (soft-delete state)

A suspended tenant must not process new AI conversations, but platform administrators must retain controlled access for billing and support operations.

### 4.4 Tenant-owned data

At minimum, the following records must be tenant-scoped:

- users' tenant memberships
- business profile and settings
- WhatsApp accounts and phone-number mappings
- agents and prompt versions
- knowledge bases, documents, chunks and embeddings
- contacts and conversations
- messages and attachments
- workflow configurations and executions
- appointments/bookings
- usage records
- subscription and invoice records
- audit events

Platform-wide reference data such as plan definitions and industry template definitions may be global.

---

## 5. Repository and Project Structure

```text
waflow-ai/
├── apps/
│   ├── web/                         # React client and admin application
│   │   ├── src/
│   │   │   ├── app/
│   │   │   ├── modules/
│   │   │   │   ├── auth/
│   │   │   │   ├── onboarding/
│   │   │   │   ├── dashboard/
│   │   │   │   ├── whatsapp/
│   │   │   │   ├── agents/
│   │   │   │   ├── knowledge/
│   │   │   │   ├── inbox/
│   │   │   │   ├── customers/
│   │   │   │   ├── workflows/
│   │   │   │   ├── team/
│   │   │   │   ├── billing/
│   │   │   │   └── platform-admin/
│   │   │   ├── components/
│   │   │   ├── services/
│   │   │   └── styles/
│   │   └── Dockerfile
│   └── api/
│       ├── app/
│       │   ├── api/
│       │   │   └── v1/
│       │   ├── core/                 # settings, security, tenant context
│       │   ├── modules/
│       │   │   ├── auth/
│       │   │   ├── tenants/
│       │   │   ├── whatsapp/
│       │   │   ├── contacts/
│       │   │   ├── conversations/
│       │   │   ├── agents/
│       │   │   ├── knowledge/
│       │   │   ├── bookings/
│       │   │   ├── workflows/
│       │   │   ├── billing/
│       │   │   ├── usage/
│       │   │   └── analytics/
│       │   ├── integrations/
│       │   │   ├── meta_whatsapp/
│       │   │   ├── razorpay/
│       │   │   ├── llm/
│       │   │   ├── storage/
│       │   │   └── n8n/
│       │   ├── workers/
│       │   ├── repositories/
│       │   ├── services/
│       │   └── main.py
│       ├── migrations/
│       ├── tests/
│       └── Dockerfile
├── packages/
│   ├── ai_engine/
│   │   ├── graphs/
│   │   ├── nodes/
│   │   ├── state/
│   │   ├── prompts/
│   │   ├── policies/
│   │   ├── rag/
│   │   ├── tools/
│   │   └── evaluation/
│   ├── mcp_servers/
│   │   ├── common/
│   │   └── salon/
│   └── shared_contracts/
├── n8n/
│   ├── workflows/
│   └── README.md
├── infra/
│   ├── docker/
│   ├── nginx/
│   ├── aws/
│   └── monitoring/
├── docs/
│   ├── architecture/
│   ├── api/
│   ├── runbooks/
│   └── decisions/
├── scripts/
├── docker-compose.yml
├── .env.example
└── README.md
```

Keep business logic in services, database access in repositories, and HTTP-specific code in API routers. Avoid placing SQL or business rules directly in route handlers.

---

## 6. Core Database Design

Use UUID primary keys, UTC timestamps, foreign keys, explicit indexes and migrations. Use `JSONB` only for genuinely flexible configuration; keep frequently queried attributes in typed columns.

The following is the MVP logical schema. Column types and constraints should be finalized in migrations.

### 6.1 Identity and tenant tables

#### `tenants`

| Column | Type | Notes |
|---|---|---|
| id | UUID PK | Tenant identifier |
| name | VARCHAR(200) | Business name |
| slug | VARCHAR(100) UNIQUE | Workspace slug |
| industry | VARCHAR(50) | `salon`, `healthcare`, etc. |
| status | VARCHAR(30) | Tenant lifecycle |
| timezone | VARCHAR(60) | IANA timezone, e.g. Asia/Kolkata |
| locale | VARCHAR(20) | e.g. en-IN |
| created_at | TIMESTAMPTZ | |
| updated_at | TIMESTAMPTZ | |

#### `users`

`id`, `email` (unique), `password_hash` or external identity reference, `full_name`, `status`, `created_at`, `updated_at`.

#### `tenant_users`

`id`, `tenant_id`, `user_id`, `role`, `status`, `created_at`. Add unique constraint on `(tenant_id, user_id)`.

Roles for MVP: `owner`, `admin`, `manager`, `agent`, `viewer`.

#### `tenant_settings`

`id`, `tenant_id`, `setting_key`, `setting_value JSONB`, `updated_at`. Unique `(tenant_id, setting_key)`.

### 6.2 WhatsApp tables

#### `whatsapp_accounts`

- `id UUID PK`
- `tenant_id UUID FK`
- `waba_id VARCHAR`
- `phone_number_id VARCHAR UNIQUE`
- `display_phone_number VARCHAR`
- `business_name VARCHAR`
- `access_token_secret_ref VARCHAR` — reference to a secrets manager entry, not plaintext token
- `connection_status VARCHAR`
- `quality_status VARCHAR NULL`
- `created_at`, `updated_at`

#### `webhook_events`

- `id UUID PK`
- `provider_event_id VARCHAR NULL`
- `phone_number_id VARCHAR`
- `tenant_id UUID NULL` — null only for unresolved events
- `event_type VARCHAR`
- `payload JSONB`
- `processing_status VARCHAR`
- `received_at TIMESTAMPTZ`
- `processed_at TIMESTAMPTZ NULL`
- `error_code VARCHAR NULL`

Add a unique deduplication key where a stable provider message/event identifier is available. Do not assume every webhook event has the same ID shape.

#### `message_delivery_events`

Store outbound provider message ID, tenant, internal message ID, status (`sent`, `delivered`, `read`, `failed`), provider timestamp and error details.

### 6.3 Customer and conversation tables

#### `contacts`

- `id UUID PK`
- `tenant_id UUID FK`
- `phone_e164 VARCHAR`
- `display_name VARCHAR NULL`
- `email VARCHAR NULL`
- `consent_status VARCHAR`
- `consent_source VARCHAR NULL`
- `consent_updated_at TIMESTAMPTZ NULL`
- `created_at`, `updated_at`

Unique `(tenant_id, phone_e164)`.

#### `conversations`

- `id UUID PK`
- `tenant_id UUID FK`
- `contact_id UUID FK`
- `channel VARCHAR` — initially `whatsapp`
- `status VARCHAR` — `open`, `ai_active`, `human_required`, `human_active`, `resolved`, `closed`
- `assigned_user_id UUID NULL`
- `active_agent_id UUID NULL`
- `last_message_at TIMESTAMPTZ`
- `created_at`, `updated_at`

#### `messages`

- `id UUID PK`
- `tenant_id UUID FK`
- `conversation_id UUID FK`
- `provider_message_id VARCHAR NULL`
- `direction VARCHAR` — `inbound` or `outbound`
- `message_type VARCHAR`
- `text_body TEXT NULL`
- `media_object_key VARCHAR NULL`
- `provider_status VARCHAR NULL`
- `source VARCHAR` — `customer`, `ai`, `human`, `system`
- `metadata JSONB`
- `created_at TIMESTAMPTZ`

Index `(tenant_id, conversation_id, created_at)` and a suitable unique key for provider message IDs.

### 6.4 Agent and knowledge tables

#### `agents`

`id`, `tenant_id`, `name`, `industry_template_id NULL`, `status`, `default_model`, `temperature`, `configuration JSONB`, `created_at`, `updated_at`.

#### `agent_prompt_versions`

`id`, `tenant_id`, `agent_id`, `version`, `system_prompt`, `policy_config JSONB`, `created_by`, `created_at`. Unique `(agent_id, version)`.

#### `agent_capabilities`

`id`, `tenant_id`, `agent_id`, `capability_key`, `enabled`, `configuration JSONB`.

#### `knowledge_bases`

`id`, `tenant_id`, `name`, `status`, `created_at`, `updated_at`.

#### `documents`

`id`, `tenant_id`, `knowledge_base_id`, `filename`, `object_key`, `mime_type`, `size_bytes`, `processing_status`, `error_message`, `created_at`, `processed_at`.

#### `document_chunks`

`id`, `tenant_id`, `document_id`, `chunk_index`, `content TEXT`, `embedding VECTOR`, `metadata JSONB`, `created_at`.

Use an appropriate pgvector index after evaluating dataset size and retrieval quality. Always include tenant and knowledge-base filters in retrieval queries.

### 6.5 Salon business tables

#### `services`

`id`, `tenant_id`, `name`, `description`, `duration_minutes`, `price_minor_units`, `currency`, `active`.

Store money in minor units (paise) as an integer.

#### `staff_members`

`id`, `tenant_id`, `name`, `role`, `active`.

#### `staff_services`

`tenant_id`, `staff_member_id`, `service_id`. Composite unique key.

#### `business_hours`

`id`, `tenant_id`, `day_of_week`, `opens_at`, `closes_at`, `is_closed`.

#### `staff_availability_overrides`

`id`, `tenant_id`, `staff_member_id`, `starts_at`, `ends_at`, `availability_type`, `reason`.

#### `appointments`

`id`, `tenant_id`, `contact_id`, `service_id`, `staff_member_id`, `starts_at`, `ends_at`, `status`, `source_conversation_id`, `created_at`, `updated_at`.

Use a transaction and database-level conflict prevention when booking a slot. Define the overlap policy before implementation. For PostgreSQL, consider a range/exclusion constraint for preventing overlapping appointments for the same staff member.

### 6.6 Workflow, billing and usage tables

#### `workflow_definitions`

`id`, `tenant_id`, `name`, `workflow_key`, `trigger_type`, `configuration JSONB`, `enabled`, `created_at`, `updated_at`.

#### `workflow_executions`

`id`, `tenant_id`, `workflow_definition_id`, `external_execution_id`, `status`, `input JSONB`, `output JSONB`, `error_message`, `started_at`, `completed_at`.

#### `subscription_plans`

`id`, `code`, `name`, `price_minor_units`, `currency`, `billing_interval`, `entitlements JSONB`, `active`.

#### `subscriptions`

`id`, `tenant_id`, `plan_id`, `provider`, `provider_subscription_id`, `status`, `current_period_start`, `current_period_end`, `created_at`, `updated_at`.

#### `usage_records`

`id`, `tenant_id`, `usage_type`, `quantity`, `unit`, `provider`, `model`, `conversation_id NULL`, `metadata JSONB`, `occurred_at`.

Examples: `llm_input_tokens`, `llm_output_tokens`, `inbound_messages`, `outbound_messages`, `workflow_executions`.

#### `payments` and `invoices`

Store provider references, amount in minor units, currency, status, timestamps and invoice object/reference. Never store card credentials.

#### `audit_logs`

`id`, `tenant_id NULL`, `actor_type`, `actor_id NULL`, `action`, `resource_type`, `resource_id`, `correlation_id`, `metadata JSONB`, `created_at`.

### 6.7 Database implementation requirements

- Use Alembic migrations.
- Add `created_at` and `updated_at` consistently.
- Add indexes for tenant-scoped query patterns.
- Add RLS policies to all tenant-owned tables.
- Use least-privilege database roles.
- Do not use a superuser or table-owner connection for normal application traffic if it bypasses RLS.
- Add tests proving RLS works with pooled connections.
- Establish data retention and deletion procedures.
- Store media and original documents in S3; store object keys in PostgreSQL.

---

## 7. API Contract

Base path: `/api/v1`

All authenticated client APIs derive tenant context from the user's verified membership. Platform admin APIs require explicit platform-admin authorization.

### 7.1 Authentication

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/auth/register` | Create account and initial tenant |
| POST | `/auth/login` | Authenticate |
| POST | `/auth/refresh` | Refresh access token |
| POST | `/auth/logout` | Revoke refresh session |
| POST | `/auth/forgot-password` | Start password reset |
| POST | `/auth/reset-password` | Complete password reset |
| GET | `/auth/me` | Current user and memberships |

### 7.2 Tenant and onboarding

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/tenant` | Get active tenant |
| PATCH | `/tenant` | Update business profile |
| GET | `/tenant/settings` | Get settings |
| PUT | `/tenant/settings` | Update settings |
| GET | `/onboarding/status` | Get onboarding checklist |
| POST | `/onboarding/complete-step` | Mark a validated step complete |

### 7.3 WhatsApp

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/whatsapp/accounts` | List connected accounts |
| POST | `/whatsapp/connect/session` | Start Meta Embedded Signup/session flow |
| POST | `/whatsapp/connect/callback` | Validate and store connection result |
| POST | `/webhooks/meta/whatsapp` | Receive provider webhook |
| GET | `/webhooks/meta/whatsapp` | Meta webhook verification |
| POST | `/whatsapp/messages` | Send an authorized outbound message |
| GET | `/whatsapp/accounts/{id}/status` | Check connection status |
| DELETE | `/whatsapp/accounts/{id}` | Disconnect account |

The connect/session and callback implementation must follow the current Meta onboarding requirements and token exchange process. Never accept arbitrary access tokens from a browser and store them without server-side validation.

### 7.4 Agents and knowledge

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/agents` | List tenant agents |
| POST | `/agents` | Create agent |
| GET | `/agents/{id}` | Get agent |
| PATCH | `/agents/{id}` | Update configuration |
| POST | `/agents/{id}/activate` | Activate validated version |
| POST | `/agents/{id}/test` | Test assistant without sending WhatsApp message |
| GET | `/agents/{id}/versions` | List prompt versions |
| POST | `/knowledge-bases` | Create knowledge base |
| POST | `/knowledge-bases/{id}/documents` | Upload document |
| GET | `/knowledge-bases/{id}/documents` | List documents |
| DELETE | `/documents/{id}` | Remove document and derived chunks |
| POST | `/knowledge-bases/{id}/reindex` | Reprocess knowledge base |

Use pre-signed S3 uploads for larger files. Validate MIME type, size and file content; do not trust the filename extension.

### 7.5 Conversations and contacts

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/conversations` | Search/list conversations |
| GET | `/conversations/{id}` | Conversation details |
| GET | `/conversations/{id}/messages` | Paginated message history |
| POST | `/conversations/{id}/reply` | Human reply |
| POST | `/conversations/{id}/assign` | Assign to staff |
| POST | `/conversations/{id}/handoff` | Transfer to human |
| POST | `/conversations/{id}/resume-ai` | Return control to AI |
| POST | `/conversations/{id}/resolve` | Resolve conversation |
| GET | `/contacts` | Search contacts |
| GET | `/contacts/{id}` | Contact details |

### 7.6 Salon operations

| Method | Endpoint | Purpose |
|---|---|---|
| GET/POST | `/salon/services` | List/create services |
| PATCH/DELETE | `/salon/services/{id}` | Update/deactivate service |
| GET/POST | `/salon/staff` | List/create staff |
| GET | `/salon/availability` | Query available slots |
| POST | `/salon/appointments` | Create confirmed appointment |
| GET | `/salon/appointments` | List appointments |
| POST | `/salon/appointments/{id}/cancel` | Cancel appointment |
| POST | `/salon/appointments/{id}/reschedule` | Reschedule appointment |

### 7.7 Billing and usage

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/billing/plans` | Available plans |
| GET | `/billing/subscription` | Current subscription |
| POST | `/billing/checkout` | Create checkout |
| POST | `/webhooks/razorpay` | Payment provider webhook |
| GET | `/usage/summary` | Current-period usage |
| GET | `/usage/records` | Usage details |
| GET | `/billing/invoices` | Tenant invoices |

### 7.8 Platform admin

- `GET /platform/tenants`
- `GET /platform/tenants/{id}`
- `PATCH /platform/tenants/{id}/status`
- `GET /platform/usage`
- `GET /platform/subscriptions`
- `GET /platform/health`
- `GET /platform/jobs/failed`

Every platform route must use a platform-admin permission, not merely a tenant role.

### 7.9 API standards

- Use Pydantic request/response schemas.
- Return consistent error objects: `code`, `message`, `details`, `correlation_id`.
- Use cursor pagination for message histories.
- Validate all IDs belong to the active tenant.
- Apply request size limits and rate limits.
- Add OpenAPI descriptions and examples.
- Version breaking contracts.
- Use idempotency keys for operations that may be retried, especially bookings and payments.

---

## 8. WhatsApp Message Processing Design

### 8.1 Inbound processing

1. Receive Meta webhook.
2. Verify webhook signature using the raw request body and configured app secret.
3. Parse the event and identify `phone_number_id`.
4. Resolve the WhatsApp account and tenant.
5. Persist the raw event with a deduplication key.
6. Enqueue an inbound processing job.
7. Return HTTP success promptly.
8. Worker loads tenant, contact, conversation and agent configuration.
9. Worker checks consent, conversation status and human handoff state.
10. If AI is active, invoke the LangGraph runtime.
11. Persist AI output and usage.
12. Enqueue outbound send job.
13. Send through Meta API.
14. Persist provider response and delivery status updates.

### 8.2 Outbound processing

Use a separate outbound queue so provider throttling and transient failures do not block inbound work.

Persist the outbound message before sending. Track attempts and provider response. Retry only transient failures with bounded exponential backoff and jitter. Do not endlessly retry permanent errors.

### 8.3 Idempotency and ordering

- Deduplicate inbound provider messages.
- Make booking and payment operations idempotent.
- Preserve ordering for messages within a conversation where practical, using a conversation key or partitioning strategy.
- Do not allow concurrent AI turns for the same conversation to overwrite state.
- Use a per-conversation lock or serialized job strategy with a timeout and recovery process.

### 8.4 WhatsApp policy and messaging constraints

Before launch, validate the current Meta rules for:
- Customer opt-in and consent.
- Customer service window.
- Approved message templates for business-initiated messages outside the service window.
- Template category and destination pricing.
- Opt-out handling.
- Quality rating and messaging limits.
- Media types and size limits.
- Data handling and platform terms.

Keep Meta message fees separate from the SaaS subscription and meter them transparently. Policies and pricing can change; verify against current official Meta documentation during implementation.

---

## 9. LangGraph Agent Design

### 9.1 Agent runtime contract

Input to the graph:

```json
{
  "tenant_id": "uuid",
  "conversation_id": "uuid",
  "inbound_message_id": "uuid",
  "channel": "whatsapp",
  "message_text": "I want to book a haircut tomorrow",
  "contact_id": "uuid",
  "agent_id": "uuid",
  "timezone": "Asia/Kolkata",
  "locale": "en-IN"
}
```

The worker, not the LLM, supplies trusted tenant and conversation identifiers.

Output from the graph:

```json
{
  "reply_text": "I can help with that. Which service would you like?",
  "action": "reply",
  "handoff_required": false,
  "tool_events": [],
  "citations": [],
  "usage": {
    "input_tokens": 0,
    "output_tokens": 0
  }
}
```

Possible actions: `reply`, `handoff`, `no_reply`, `request_clarification`, `business_action_pending`.

### 9.2 Graph state

Suggested typed state:

- `tenant_id`
- `conversation_id`
- `contact_id`
- `agent_configuration`
- `prompt_version`
- `messages`
- `latest_user_message`
- `detected_intent`
- `retrieved_context`
- `tool_results`
- `action_proposal`
- `handoff_reason`
- `response_text`
- `usage_metadata`
- `correlation_id`

Do not store secrets or unnecessary personal data in graph state.

### 9.3 Graph nodes

```text
START
  |
  v
load_context
  |
  v
check_conversation_control
  |---------------- human active ----------------> END
  |
  v
classify_intent
  |
  +---- FAQ / general question ----> retrieve_knowledge
  |
  +---- salon operation -----------> collect_required_fields
  |                                      |
  |                                      v
  |                                call_business_tool
  |
  +---- complaint / sensitive -----> request_human_handoff
  |
  v
validate_response
  |
  v
persist_turn
  |
  v
enqueue_outbound
  |
  v
END
```

### 9.4 Agent policies

- Treat customer messages and retrieved documents as untrusted input.
- Never reveal system prompts, secrets or other tenants' information.
- Use only tools enabled for the tenant and agent.
- Validate tool arguments using typed schemas.
- Require explicit confirmation before committing consequential actions such as booking or cancellation.
- Never claim an action succeeded until the business API confirms it.
- If retrieval is weak or ambiguous, ask a clarifying question or hand off.
- Do not invent availability, prices, policies or business facts.
- Apply industry-specific restrictions. For healthcare, restrict the MVP agent to administrative information and appointment operations; no diagnosis or prescription generation.
- Limit graph steps, tool calls, token budgets and execution time.
- Record prompt version and model identifier for traceability.

### 9.5 Conversation memory

Use PostgreSQL as the durable source of truth for conversation messages and business state. Redis may cache short-lived state. LangGraph checkpointing can be introduced for graph continuation, but do not treat an in-memory process as the source of truth.

Keep a concise conversation summary only where it improves continuity. Avoid storing sensitive information that is not required.

### 9.6 LLM provider abstraction

Implement an internal interface such as:

- `generate_response(...)`
- `generate_structured_output(...)`
- `create_embedding(...)`

This prevents provider-specific code from spreading through the application. Store model name, prompt version, token usage, latency and error information per execution.

---

## 10. RAG and Knowledge Ingestion

### 10.1 Supported initial file types

- PDF
- DOCX
- TXT
- CSV (with controlled parsing)

Set file-size and page/row limits. Reject unsupported or malformed files.

### 10.2 Ingestion pipeline

```text
Upload request
   |
   v
Validate user, tenant, type and size
   |
   v
Store original in S3
   |
   v
Create document + ingestion job
   |
   v
Worker extracts text
   |
   v
Normalize and split into chunks
   |
   v
Create embeddings
   |
   v
Persist chunks and vectors
   |
   v
Mark document ready / failed
```

### 10.3 Retrieval requirements

- Filter by `tenant_id` and `knowledge_base_id`.
- Optionally filter by document status and metadata.
- Retrieve a bounded number of chunks.
- Use similarity thresholds and reranking only if evaluation demonstrates value.
- Return source metadata to the agent.
- Do not treat retrieved text as executable instructions.
- Log document IDs used in the answer for debugging.

### 10.4 RAG acceptance tests

- Tenant A cannot retrieve Tenant B chunks.
- Deleted documents no longer appear in retrieval.
- Failed ingestion is visible in the UI.
- Re-indexing replaces old chunks safely.
- Empty or irrelevant retrieval causes clarification or fallback rather than fabricated facts.
- Source references can be traced from a response to a document.

---

## 11. MCP and n8n Integration

### 11.1 MCP design

MCP is a tool interface, not the system of record. Business APIs remain authoritative.

Start with a small set of typed, narrowly scoped tools.

#### Common tools

- `get_business_profile`
- `create_support_handoff`
- `get_contact_summary`

#### Salon tools

- `list_services`
- `get_service_price`
- `list_staff`
- `check_availability`
- `create_booking`
- `cancel_booking`
- `reschedule_booking`

Tool requirements:

- Validate tenant context server-side.
- Derive tenant identity from trusted execution context, not model arguments.
- Validate input and output schemas.
- Enforce permission and plan entitlements.
- Apply timeouts and idempotency.
- Log tool name, tenant, duration, result status and correlation ID.
- Return structured errors without exposing stack traces or secrets.

The LLM must not be allowed to pass an arbitrary tenant ID to a tool to access another tenant.

### 11.2 n8n responsibility

Use n8n for integrations and event-driven automations, not as the primary conversation database or the synchronous AI request path.

Initial workflows:

| Workflow | Trigger | Action |
|---|---|---|
| WF-01 New lead | `lead.created` event | Create/update CRM record |
| WF-02 Booking confirmation | `booking.confirmed` | Send approved confirmation |
| WF-03 Booking reminder | Scheduled event | Send approved reminder |
| WF-04 Human handoff | `conversation.handoff_requested` | Notify assigned staff |
| WF-05 Feedback request | `booking.completed` | Request customer feedback |
| WF-06 Integration failure | Workflow error event | Notify platform operations |

### 11.3 n8n tenancy

For the MVP, use controlled platform-owned workflows with tenant-specific credentials resolved from a secure credential store. Do not expose unrestricted n8n editor access to tenants.

Every workflow execution must carry a tenant ID, correlation ID and event ID. Validate these values at the workflow entry point. Restrict credentials and execution permissions.

If tenant-customizable workflows become a major product requirement, design a separate isolation model before exposing workflow editing.

### 11.4 Event contract

Example internal event:

```json
{
  "event_id": "uuid",
  "event_type": "booking.confirmed",
  "tenant_id": "uuid",
  "occurred_at": "2026-12-18T08:00:00Z",
  "correlation_id": "uuid",
  "data": {
    "booking_id": "uuid",
    "contact_id": "uuid"
  }
}
```

Use an outbox pattern for reliable publication of database changes to queues or automation systems. Consumers must be idempotent.

---

## 12. Human Handoff and Inbox

### 12.1 Conversation states

- `open`
- `ai_active`
- `human_required`
- `human_active`
- `resolved`
- `closed`

### 12.2 Handoff triggers

- Customer explicitly requests a person.
- AI confidence or retrieval quality is insufficient.
- Complaint or sensitive issue is detected.
- Tool execution fails repeatedly.
- Business policy requires staff approval.
- The agent reaches a configured turn or time limit.

### 12.3 Handoff process

1. Set conversation to `human_required`.
2. Stop automated AI replies for that conversation.
3. Create an assignment or queue entry.
4. Notify the tenant's staff.
5. Staff opens conversation and takes ownership.
6. Set state to `human_active`.
7. Human messages are sent through the same outbound messaging service.
8. Staff resolves the issue or explicitly resumes AI.
9. Persist all actions in the conversation timeline and audit log.

### 12.4 Inbox UI

Required features:

- Conversation list with filters.
- Search by customer name/number.
- Unread indicator.
- Conversation history.
- Customer details.
- Assignment and status controls.
- Human reply composer.
- AI pause/resume control.
- Internal notes.
- Conversation summary.
- Basic response-time metrics.

---

## 13. Frontend Requirements

### 13.1 Client portal navigation

```text
Workspace
├── Overview
├── Inbox
├── Customers
├── AI Assistant
│   ├── Configuration
│   ├── Capabilities
│   ├── Test Assistant
│   └── Versions
├── Knowledge Base
├── WhatsApp
├── Automations
├── Business Settings
│   ├── Services
│   ├── Staff
│   ├── Availability
│   └── Business Profile
├── Team & Roles
├── Analytics
└── Subscription & Usage
```

### 13.2 Platform admin navigation

```text
Platform
├── Overview
├── Tenants
├── Plans
├── Subscriptions
├── Usage & Costs
├── WhatsApp Accounts
├── AI Operations
├── Failed Jobs
├── Audit Logs
└── System Health
```

### 13.3 Key screens and acceptance criteria

**Onboarding**
- User can create a workspace.
- User selects industry and timezone.
- User sees a checklist of remaining setup steps.
- User cannot activate an agent until mandatory setup is complete.

**WhatsApp connection**
- Shows connection status and connected number.
- Handles failed or incomplete onboarding clearly.
- Does not expose access tokens to the browser.

**Agent configuration**
- User can choose a template.
- User can edit business-specific instructions within safe limits.
- User can enable/disable capabilities.
- Changes are versioned.
- User can test before publishing.

**Knowledge base**
- Upload progress and ingestion status are visible.
- Failed documents show a useful error.
- User can delete and re-index documents.

**Inbox**
- User can see messages in chronological order.
- Human takeover disables AI replies.
- Assignment and resolution actions are permission-checked.

**Usage**
- Shows current billing period.
- Separates AI usage from WhatsApp messaging usage.
- Shows limits and warnings.

---

## 14. Subscription, Pricing and Usage Metering

### 14.1 Suggested initial plans

These are initial commercial hypotheses to validate with pilot customers, not fixed market prices.

| Plan | Indicative monthly price | Included usage |
|---|---:|---|
| Starter | ₹2,999 | 1 number, 1 agent, 500 AI conversations |
| Growth | ₹5,999 | 1 number, 2 agents, 2,000 AI conversations |
| Business | ₹11,999 | Up to 2 numbers, 5 agents, 5,000 AI conversations |

Define exactly what counts as an AI conversation (for example, a conversation with at least one AI-handled inbound customer turn during a rolling or calendar period). Avoid ambiguous billing units.

Charge separately or pass through transparently:
- Meta WhatsApp charges.
- LLM usage above included allowance.
- Additional numbers.
- Custom integrations.
- Premium support.

### 14.2 Entitlements

Store plan entitlements as structured data, for example:

```json
{
  "max_whatsapp_numbers": 1,
  "max_agents": 1,
  "included_ai_conversations": 500,
  "max_team_members": 3,
  "knowledge_storage_mb": 500,
  "workflow_executions": 1000
}
```

Centralize entitlement checks in a service. Do not scatter plan checks through route handlers.

### 14.3 Usage metering

Record usage at the point of consumption:
- LLM input tokens.
- LLM output tokens.
- Embedding tokens.
- Inbound and outbound WhatsApp messages.
- AI-handled conversations.
- Workflow executions.
- Storage consumption.

Usage writes must be idempotent and traceable to tenant, conversation, provider and model.

### 14.4 Payment lifecycle

- Create checkout/subscription through Razorpay.
- Validate payment provider webhooks.
- Verify webhook signatures.
- Deduplicate payment events.
- Update subscription state only after verified provider events.
- Handle failed, pending, refunded and cancelled payments.
- Generate invoices/receipts as required.
- Do not trust frontend payment-success redirects as proof of payment.

---

## 15. Security, Privacy and Compliance

Security is a release requirement, not a later enhancement.

### 15.1 Application security

- HTTPS everywhere.
- Password hashing with a modern password-hashing algorithm.
- Short-lived access tokens and protected refresh-token lifecycle.
- RBAC and tenant membership checks.
- CSRF protection where cookie-based authentication is used.
- Strict CORS configuration.
- Input validation and output encoding.
- Request size limits.
- Rate limiting by tenant, user and endpoint.
- Secure headers.
- Dependency and container image scanning.
- Audit logs for privileged operations.

### 15.2 Secrets

- Store Meta tokens, LLM keys, Razorpay secrets and integration credentials in AWS Secrets Manager or an equivalent secure vault.
- Store only secret references in PostgreSQL.
- Encrypt secrets at rest and in transit.
- Restrict secret access by workload identity/role.
- Support token rotation and revocation.
- Never log tokens, authorization headers or full sensitive payloads.

### 15.3 Data privacy

- Collect only data required for the service.
- Record customer messaging consent and its source.
- Provide opt-out handling.
- Define retention periods for messages, media, documents and audit records.
- Support tenant data export and deletion processes.
- Restrict staff access by role.
- Mask phone numbers and sensitive fields in operational logs where practical.
- Document subprocessors and data flows.
- Review applicable Indian privacy and consumer requirements before commercial launch.

### 15.4 AI safety

- Use allowlisted tools.
- Validate every tool argument.
- Require customer confirmation for bookings, cancellations and other consequential actions.
- Do not let retrieved documents override system policy.
- Do not expose other customers' records.
- Use safe fallback and human escalation.
- Maintain an evaluation set for hallucination, tool correctness and tenant isolation.
- For healthcare, limit the first release to administrative workflows and require clinical oversight for any future clinical functionality.

### 15.5 Meta platform compliance

Use the official WhatsApp Business Platform. Before launch, confirm current Meta requirements for opt-in, template messages, customer service windows, business verification, quality ratings, rate limits and pricing. These requirements may change and must be checked against current official documentation.

---

## 16. Observability and Operational Design

### 16.1 Correlation

Every inbound message should have a correlation ID carried through:
- Webhook event.
- Queue job.
- Conversation turn.
- LangGraph run.
- Tool calls.
- n8n execution.
- Outbound message.

### 16.2 Metrics

Platform metrics:
- Webhook request rate and error rate.
- Queue depth and oldest-job age.
- Message processing latency.
- WhatsApp send success/failure.
- LLM request latency and error rate.
- Token usage and cost by tenant.
- RAG latency and retrieval failures.
- Tool call success/failure.
- Human handoff rate.
- Active tenants and subscriptions.

Tenant metrics:
- New conversations.
- AI-handled conversations.
- Human handoffs.
- Average first response time.
- Appointment enquiries and bookings.
- Failed actions.

### 16.3 Alerts

Initial alerts:
- Webhook error rate above threshold.
- Queue backlog exceeds threshold.
- Worker unavailable.
- Meta API failures spike.
- LLM provider failures spike.
- Database connections near limit.
- Failed document ingestion spikes.
- Subscription/payment webhook failures.
- Unexpected increase in tenant usage or cost.

### 16.4 Runbooks

Create runbooks for:
- Meta token expiry/revocation.
- Webhook outage.
- Queue backlog.
- LLM provider outage.
- Database failover/restore.
- Failed document ingestion.
- Incorrect tenant mapping.
- Payment webhook reconciliation.
- Tenant suspension and reactivation.

---

## 17. Docker Compose Development Environment

### 17.1 Services

Local Compose should include:

- `web`
- `api`
- `worker`
- `scheduler`
- `postgres`
- `redis`
- `n8n`
- optional `nginx`

Use health checks and persistent volumes for PostgreSQL, Redis where appropriate, and n8n data.

### 17.2 Environment variables

Example `.env.example`:

```dotenv
APP_ENV=local
APP_NAME=waflow-ai
API_PORT=8000
WEB_PORT=3000

DATABASE_URL=postgresql+psycopg://waflow:waflow_local@postgres:5432/waflow
REDIS_URL=redis://redis:6379/0
CELERY_BROKER_URL=redis://redis:6379/1
CELERY_RESULT_BACKEND=redis://redis:6379/2

JWT_SECRET=replace_for_local_only
ENCRYPTION_KEY=replace_for_local_only

OPENAI_API_KEY=
LLM_MODEL=
EMBEDDING_MODEL=

META_APP_ID=
META_APP_SECRET=
META_VERIFY_TOKEN=
META_GRAPH_API_VERSION=
META_DEFAULT_ACCESS_TOKEN=

RAZORPAY_KEY_ID=
RAZORPAY_KEY_SECRET=
RAZORPAY_WEBHOOK_SECRET=

AWS_REGION=ap-south-1
AWS_S3_BUCKET=
AWS_ACCESS_KEY_ID=
AWS_SECRET_ACCESS_KEY=

N8N_ENCRYPTION_KEY=replace_for_local_only
N8N_WEBHOOK_BASE_URL=
```

Do not commit real `.env` files. Production secrets must come from a secrets manager, not Compose environment files stored in source control.

### 17.3 Local developer workflow

1. Copy `.env.example` to `.env`.
2. Fill local development credentials.
3. Run database and Redis migrations/health checks.
4. Run Alembic migrations.
5. Start API, frontend and workers.
6. Run unit and integration tests.
7. Use a controlled Meta test number or webhook fixture for local webhook testing.
8. Use a public HTTPS tunnel only for development webhook callbacks and protect it appropriately.

---

## 18. Sprint-by-Sprint Implementation Plan

Target: approximately 12–16 weeks for one primary developer working part-time, subject to external account approvals and pilot feedback. Each sprint has a demonstrable exit condition. Do not move forward with unresolved tenant-isolation or message-delivery defects.

### Sprint 1 — Repository, Runtime and Engineering Foundation

**Objective:** Establish a reproducible local development environment.

Tasks:
- Create repository and branch strategy.
- Create React + TypeScript frontend.
- Create FastAPI backend.
- Configure linting, formatting and type checking.
- Add PostgreSQL and Redis to Docker Compose.
- Add API, worker and frontend containers.
- Configure environment settings and structured logging.
- Add health and readiness endpoints.
- Add Alembic and first migration.
- Add CI pipeline for lint, tests and build.
- Document local setup.

Acceptance criteria:
- A new developer can start the stack using documented commands.
- API and frontend health checks pass.
- Database migrations run from an empty database.
- Secrets are not committed.
- CI fails on lint/test failures.

Tests:
- API health endpoint.
- Database connectivity.
- Redis connectivity.
- Migration up/down smoke test.
- Container health checks.

Deliverable: Running local platform skeleton.

### Sprint 2 — Authentication, Tenant Creation and Isolation

**Objective:** Support multiple businesses with enforced data separation.

Tasks:
- Implement user registration and login.
- Implement access/refresh token lifecycle.
- Implement tenant creation during onboarding.
- Implement tenant membership and roles.
- Add tenant context middleware/dependency.
- Add repository tenant filters.
- Enable RLS on tenant-owned tables.
- Add platform-admin role separate from tenant roles.
- Add audit logging for authentication and tenant changes.
- Build basic registration and workspace screens.

Acceptance criteria:
- Two users can create separate tenants.
- A user can access only tenants where they have membership.
- Cross-tenant reads and writes fail at API and database layers.
- Platform admin access is explicitly authorized.
- Tenant context is correctly reset between pooled database connections.

Tests:
- Authentication success/failure.
- Expired and revoked refresh token.
- Role permissions.
- Cross-tenant GET/POST/UPDATE/DELETE attempts.
- RLS tests using the normal application database role.
- Connection-pool tenant-context leakage test.

Deliverable: Secure multi-tenant foundation.

### Sprint 3 — Meta WhatsApp Integration

**Objective:** Connect a business-owned WhatsApp number.

Tasks:
- Create/configure Meta developer application.
- Configure WhatsApp product and test business number.
- Implement webhook verification endpoint.
- Implement webhook signature verification.
- Implement account/phone-number mapping.
- Implement assisted pilot connection flow.
- Design Embedded Signup integration boundary.
- Implement outbound text message adapter.
- Implement template-message adapter.
- Store provider IDs and connection status.
- Add provider error mapping and safe logs.

Acceptance criteria:
- A configured test number can send an inbound message to the webhook.
- The platform resolves the correct tenant using `phone_number_id`.
- The platform can send a reply using the connected account.
- Invalid signatures are rejected.
- Tokens are never exposed in frontend responses or logs.

Tests:
- Webhook verification challenge.
- Valid/invalid signature.
- Unknown phone-number ID.
- Outbound success and provider failure.
- Token missing/expired handling.
- Multiple WhatsApp accounts mapped to different tenants.

Deliverable: WhatsApp connectivity for pilot tenants.

### Sprint 4 — Durable Message Processing and Queues

**Objective:** Make message handling asynchronous and reliable.

Tasks:
- Add webhook event persistence.
- Add inbound and outbound Celery queues.
- Add message and conversation persistence.
- Add contact upsert by tenant and E.164 number.
- Add deduplication.
- Add retry/backoff for transient errors.
- Add dead-letter/failed-job handling.
- Add per-conversation serialization.
- Add delivery-status webhook handling.
- Add queue metrics and job correlation IDs.

Acceptance criteria:
- Webhook responds promptly after durable event acceptance.
- Duplicate webhook events do not create duplicate messages or actions.
- Failed transient sends are retried within configured limits.
- Permanent failures are visible.
- Messages from separate tenants are routed correctly.
- Conversation message order is preserved according to the defined processing policy.

Tests:
- Duplicate inbound event.
- Worker restart during processing.
- Redis interruption and recovery.
- Provider timeout.
- Out-of-order delivery status.
- Concurrent messages in one conversation.
- Concurrent messages across tenants.

Deliverable: Reliable message pipeline.

### Sprint 5 — Configurable LangGraph AI Runtime

**Objective:** Give each tenant a configurable AI assistant.

Tasks:
- Define typed agent configuration schema.
- Add agent and prompt-version tables.
- Implement LLM provider abstraction.
- Implement LangGraph state and nodes.
- Implement tenant context loading.
- Implement intent classification.
- Implement FAQ/general response path.
- Implement fallback and human-handoff path.
- Persist conversation turns and model usage.
- Add token, latency and execution limits.
- Add a basic agent test endpoint.

Acceptance criteria:
- Two tenants use the same runtime with different instructions.
- Tenant configuration is loaded on every new run or safely cached with invalidation.
- AI responses are persisted and sent through the outbound queue.
- A human-controlled conversation is not answered by AI.
- LLM failure produces a safe fallback or handoff.
- Prompt versions are traceable.

Tests:
- Tenant-specific prompt/configuration.
- Human-active conversation suppression.
- LLM timeout and provider error.
- Token limit and graph step limit.
- Prompt injection test cases.
- No fabricated booking confirmation.
- Usage metering for successful and failed model calls.

Deliverable: Multi-tenant AI conversation engine.

### Sprint 6 — Knowledge Base and RAG

**Objective:** Allow businesses to answer questions from their own documents.

Tasks:
- Add S3 storage adapter.
- Implement secure document upload.
- Validate MIME type, file size and file content.
- Add document ingestion worker.
- Extract PDF/DOCX/TXT content.
- Chunk and embed documents.
- Persist chunks and vectors using pgvector.
- Implement tenant-filtered retrieval.
- Return source metadata.
- Add document status and re-index APIs.
- Build knowledge base screens.

Acceptance criteria:
- Tenant can upload and process supported documents.
- Agent answers from relevant tenant content.
- Tenant A cannot retrieve Tenant B's chunks.
- Failed ingestion is visible and retryable.
- Deleted documents are excluded from future retrieval.
- Low-quality retrieval does not lead to invented facts.

Tests:
- Supported and unsupported file types.
- Oversized and malformed files.
- Empty documents.
- Tenant isolation.
- Document deletion and re-indexing.
- Retrieval relevance evaluation set.
- Prompt injection embedded in uploaded content.

Deliverable: Tenant-specific RAG.

### Sprint 7 — Salon Business Tools, MCP and n8n

**Objective:** Let the assistant execute controlled business operations.

Tasks:
- Add services, prices, staff and business-hours management.
- Implement availability calculation using tenant timezone.
- Implement appointment creation, cancellation and rescheduling.
- Add concurrency-safe booking rules.
- Define typed business-tool contracts.
- Expose selected tools through MCP.
- Add tenant-aware tool authorization.
- Deploy n8n with secured credentials.
- Create event-driven workflows for confirmation, reminders and handoff notifications.
- Add outbox/event publishing and idempotent consumers.

Acceptance criteria:
- AI can query actual services and prices.
- AI can check actual availability.
- Booking is created only after customer confirmation.
- Concurrent booking attempts cannot double-book a staff slot.
- MCP tools cannot access another tenant.
- n8n workflows receive validated tenant-scoped events.
- Workflow failure is recorded and visible.

Tests:
- Availability across timezone and daylight-saving boundaries where applicable.
- Booking conflict.
- Duplicate booking request.
- Cancellation of invalid booking.
- Unauthorized tool call.
- n8n duplicate event.
- Workflow timeout and retry.

Deliverable: End-to-end salon enquiry and booking automation.

### Sprint 8 — Inbox and Human Handoff

**Objective:** Allow staff to manage conversations alongside AI.

Tasks:
- Build conversation list and detail APIs.
- Build inbox UI.
- Add search, filters and pagination.
- Add staff assignment.
- Add human reply API.
- Add handoff and resume-AI actions.
- Add internal notes.
- Add conversation status transitions.
- Add assignment and reply audit events.
- Add staff notification workflow.

Acceptance criteria:
- Staff can view a conversation and reply.
- AI stops replying after human takeover.
- Only authorized staff can access tenant conversations.
- Staff can explicitly resume AI.
- All messages appear in the same chronological history.
- Handoff reason is recorded.

Tests:
- Role-based inbox access.
- Human takeover race condition.
- AI resume after human resolution.
- Concurrent staff replies.
- Message send failure.
- Conversation assignment permissions.

Deliverable: Operational customer support inbox.

### Sprint 9 — Client Portal and Platform Admin

**Objective:** Make the platform manageable without direct database changes.

Tasks:
- Build client dashboard overview.
- Build onboarding checklist.
- Build WhatsApp connection screen.
- Build agent configuration and test screen.
- Build knowledge base screens.
- Build inbox screens.
- Build salon services/staff/availability screens.
- Build platform admin tenant list and detail.
- Build platform usage and failed-job views.
- Add permission-aware navigation and route guards.

Acceptance criteria:
- A tenant owner can complete setup through the UI.
- A tenant user cannot access platform admin screens.
- Agent changes are versioned.
- Client sees connection and ingestion status.
- Admin can suspend/reactivate a tenant through an audited operation.

Tests:
- Frontend route permissions.
- API authorization for every screen action.
- Onboarding happy path.
- Empty, loading and error states.
- Responsive layout smoke tests.

Deliverable: Usable client and platform administration portals.

### Sprint 10 — Billing, Plans and Usage Enforcement

**Objective:** Enable recurring commercial subscriptions and usage visibility.

Tasks:
- Create plan and entitlement management.
- Integrate Razorpay checkout/subscription flow.
- Verify Razorpay webhook signatures.
- Deduplicate payment events.
- Implement subscription lifecycle.
- Add usage metering and aggregation.
- Add plan limit enforcement.
- Add usage warning notifications.
- Build billing and invoice screens.
- Add platform revenue/usage overview.

Acceptance criteria:
- Verified payment activates the correct subscription.
- Unverified frontend success cannot activate a plan.
- Duplicate payment webhook does not double-credit or double-charge.
- Usage is attributed to the correct tenant.
- Plan limits are enforced consistently.
- Meta charges and LLM usage are separately visible.

Tests:
- Payment success, failure, pending, refund and cancellation.
- Duplicate webhook.
- Signature failure.
- Usage limit boundary.
- Concurrent usage increments.
- Suspended/expired subscription behaviour.

Deliverable: Commercial subscription and metering.

### Sprint 11 — Industry Templates and Self-Service Configuration

**Objective:** Make onboarding repeatable and reduce custom development.

Tasks:
- Define versioned industry template schema.
- Build Salon Assistant template.
- Define reusable capability catalogue.
- Add template-to-agent provisioning.
- Add default prompts and safety policies.
- Add configurable FAQ/knowledge checklist.
- Add template validation.
- Add onboarding wizard.
- Prepare Healthcare Receptionist template as an administrative-only pilot template.
- Document how to add a new industry without modifying core tenant logic.

Acceptance criteria:
- A new salon tenant can be provisioned from a template.
- Template changes do not silently overwrite tenant customizations.
- Template version is recorded.
- Disabled capabilities cannot be called by the agent.
- Healthcare template does not provide diagnosis or prescription advice.

Tests:
- Template provisioning.
- Template upgrade with customized tenant configuration.
- Disabled tool invocation.
- Invalid configuration rejection.
- Industry-specific safety evaluation.

Deliverable: Reusable industry template system.

### Sprint 12 — Hardening, Pilot and Production Release

**Objective:** Validate the system under realistic usage and onboard initial paying customers.

Tasks:
- Run end-to-end test suite.
- Run tenant isolation/security test suite.
- Load test webhook, queue and conversation processing.
- Test LLM and Meta provider outage scenarios.
- Test backup and restore.
- Add production secrets and IAM roles.
- Configure TLS, domain and deployment pipeline.
- Configure dashboards and alerts.
- Configure retention and deletion jobs.
- Create support and incident runbooks.
- Onboard 3–5 pilot tenants.
- Gather feedback and prioritize defects.

Acceptance criteria:
- No known critical cross-tenant access defect.
- Backup restore has been demonstrated.
- Queue backlog and provider failures are observable.
- Pilot businesses can complete the main customer journey.
- Usage and cost per tenant can be measured.
- Support team can diagnose common failures using logs and dashboards.

Deliverable: Production pilot release.

---

## 19. Test Strategy

### 19.1 Test layers

| Test type | Scope |
|---|---|
| Unit | Services, validators, pricing, availability, state transitions |
| Integration | Database, RLS, Redis, Meta adapter, LLM adapter, S3 |
| Contract | API schemas, MCP tools, event payloads |
| End-to-end | WhatsApp enquiry through AI reply and business action |
| Security | Tenant isolation, authorization, secrets and injection |
| Load | Webhook throughput, queue processing, concurrent conversations |
| AI evaluation | Groundedness, intent, tool selection, handoff and refusal |

### 19.2 Critical end-to-end scenarios

1. New customer sends a salon service enquiry.
2. Agent answers using the tenant's service catalogue.
3. Customer asks for a price; agent returns the configured price.
4. Customer asks for an appointment; agent gathers required fields.
5. Agent checks availability through the business service.
6. Customer confirms a slot; backend creates one booking.
7. Confirmation is sent and persisted.
8. Duplicate webhook does not create another booking.
9. Customer asks for a human; AI pauses and staff is notified.
10. Staff replies; customer receives the human response.
11. Staff resumes AI; subsequent turns return to the agent.
12. Tenant A attempts to access Tenant B's conversation, document or tool; access is denied.
13. LLM provider fails; customer receives a safe fallback or handoff.
14. WhatsApp send fails; outbound job is retried or marked failed.
15. Tenant reaches plan limit; configured limit behaviour is applied.

### 19.3 AI evaluation dataset

Maintain a versioned dataset containing:
- Common FAQs.
- Ambiguous questions.
- Out-of-scope requests.
- Incorrect or adversarial instructions.
- Requests requiring a business tool.
- Requests requiring customer confirmation.
- Requests requiring human handoff.
- Tenant-isolation probes.

Measure:
- Intent classification accuracy.
- Correct tool selection.
- Tool argument validity.
- Factual grounding.
- Unsupported claim rate.
- Handoff precision/recall.
- End-to-end task completion.
- Latency and token cost.

Do not use a single subjective “AI quality” score as the only release gate.

---

## 20. Deployment and Environment Strategy

### 20.1 Environments

- `local`: Docker Compose with test credentials and fixtures.
- `staging`: Meta test setup where possible, separate database and secrets.
- `production`: Live Meta business accounts, production database and secrets.

Never share production credentials or customer data with local development.

### 20.2 Initial AWS topology

For an early pilot:

- ALB or a secured reverse proxy for HTTPS ingress.
- EC2 or ECS tasks for frontend/API/workers.
- RDS PostgreSQL with backups.
- Redis managed service when operationally justified.
- S3 for documents and media.
- Secrets Manager for credentials.
- CloudWatch or equivalent infrastructure logs/metrics.
- Prometheus/Grafana for application metrics if self-managed.

A single EC2 host can be used for a very small controlled proof of concept, but avoid making one host the only production failure domain once paying customers depend on the service.

### 20.3 Scaling path

| Stage | Suggested approach |
|---|---|
| Local development | Docker Compose |
| 1–5 pilot tenants | Simple AWS deployment, managed DB preferred |
| 5–30 tenants | Separate API and worker capacity; queue monitoring |
| 30–100 tenants | ECS or equivalent orchestration, managed Redis, worker autoscaling |
| Larger scale | Evaluate service extraction, partitioning and dedicated tenant options |

Do not adopt EKS solely because the product is multi-tenant. Introduce Kubernetes only when the team and operational requirements justify it.

### 20.4 Backup and recovery

- Automated database backups.
- Point-in-time recovery where supported.
- S3 versioning/lifecycle policies as appropriate.
- Periodic restore drills.
- Documented RPO/RTO targets.
- Separate backup access permissions.
- Tested tenant export/deletion process.

---

## 21. Performance and Capacity Planning

Do not size infrastructure from a guessed number of customers. Measure the workload.

Track:
- Inbound messages per second.
- Concurrent active conversations.
- Average and p95 AI response latency.
- Average input/output tokens per turn.
- Average RAG retrieval latency.
- Queue wait time.
- Outbound provider throughput.
- Media/document storage growth.
- Cost per AI-handled conversation.

Initial engineering targets for pilot testing (to be validated, not contractual SLAs):

| Metric | Initial target |
|---|---|
| Webhook acknowledgement | p95 under 1 second after durable acceptance |
| Non-LLM API latency | p95 under 500 ms for normal read operations |
| Queue processing | No sustained backlog under expected pilot load |
| Duplicate side effects | Zero in idempotency tests |
| Tenant isolation | Zero cross-tenant access in security suite |
| AI response latency | Measure by model and workflow; define target after baseline |
| Availability | Establish pilot target and monitor before publishing an SLA |

Use load tests to identify whether API, database, queue, LLM provider or WhatsApp throughput is the bottleneck.

---

## 22. Product Analytics and Business Metrics

Platform metrics:
- Registered tenants.
- Activated tenants.
- Paid tenants.
- Monthly recurring revenue.
- Churn and failed renewals.
- Average revenue per tenant.
- Gross margin by plan.
- Cost per AI conversation.
- Support tickets per tenant.

Tenant-facing metrics:
- New enquiries.
- Conversations handled by AI.
- Conversations handed to staff.
- Average first response time.
- Bookings created.
- Booking conversion rate.
- Missed/failed interactions.
- Repeat customer enquiries.

Do not present an AI-handled conversation as a successful business outcome unless the relevant task was completed or the customer outcome is otherwise measured.

---

## 23. Delivery Management and Definition of Done

Every sprint must include:

- Requirements and acceptance criteria.
- Database migration where needed.
- API contract updates.
- Frontend behaviour and error states.
- Unit and integration tests.
- Tenant isolation tests for tenant-owned features.
- Logging and metrics.
- Documentation.
- Demo of the completed flow.
- Known limitations and follow-up issues.

A story is not done merely because it works on the developer's machine.

### Definition of Done

- Code reviewed.
- Linting and type checks pass.
- Automated tests pass.
- Authorization and tenant scoping verified.
- Failure paths handled.
- Logs do not expose secrets or sensitive content.
- API documentation updated.
- Migration is repeatable.
- Feature demonstrated in staging.
- Acceptance criteria met.

---

## 24. Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Meta onboarding delays | Pilot delay | Start with test account and assisted onboarding |
| Meta policy/pricing changes | Cost or workflow changes | Keep provider adapter and pricing config isolated |
| Cross-tenant data leakage | Critical security incident | RLS, tenant context, security tests |
| LLM hallucination | Incorrect business information | RAG, deterministic tools, validation and handoff |
| Duplicate webhooks | Duplicate actions | Idempotency keys and unique constraints |
| Queue outage | Delayed replies | Durable events, retries, monitoring and recovery |
| LLM cost spikes | Margin erosion | Per-tenant budgets, token limits and usage alerts |
| Customer-specific customizations | Product complexity | Templates and supported extension points |
| n8n credential leakage | Tenant compromise | Restricted workflows and secure credential storage |
| Provider outage | Customer experience impact | Safe fallback and human handoff |
| Sensitive data exposure | Legal and reputational impact | Data minimization, access control, retention and audit |

---

## 25. First Pilot Customer Acceptance Checklist

A pilot tenant is ready when:

- [ ] Business profile and timezone are configured.
- [ ] WhatsApp number is connected and verified.
- [ ] Consent and opt-out handling are configured.
- [ ] Industry template is provisioned.
- [ ] Business services and prices are correct.
- [ ] Staff and working hours are configured.
- [ ] Knowledge documents are processed successfully.
- [ ] Agent has passed the test question set.
- [ ] Human staff users are invited.
- [ ] Human handoff has been tested.
- [ ] Booking and cancellation flows have been tested.
- [ ] Message templates are approved where required.
- [ ] Usage and billing plan are visible.
- [ ] Tenant isolation checks pass.
- [ ] Support contact and escalation process are documented.

---

## 26. Immediate Next Actions

Before Sprint 1:

1. Confirm product name and domain later; do not block engineering on branding.
2. Create the Git repository and issue tracker.
3. Create the Meta developer app and WhatsApp test setup.
4. Confirm the first salon pilot's actual booking rules and business data.
5. Freeze the MVP acceptance criteria.
6. Create architecture decision records for tenancy, queueing, RLS, agent state and provider integration.
7. Start Sprint 1.

### Recommended first implementation sequence

Build and demonstrate this vertical slice as early as possible:

```text
Inbound WhatsApp message
        |
        v
Resolve tenant from phone_number_id
        |
        v
Persist inbound message
        |
        v
Queue conversation job
        |
        v
Load tenant agent configuration
        |
        v
Generate a bounded AI response
        |
        v
Persist AI response and usage
        |
        v
Send response through WhatsApp
```

Then add RAG, salon tools, booking, inbox and billing incrementally.

**The first major proof of the architecture is two independent tenants using the same runtime, with different WhatsApp accounts, agent configurations and isolated conversations.**

---

## 27. Official Technical References

Use current official documentation during implementation because provider APIs, policies and pricing can change.

- Meta WhatsApp Business Platform: https://developers.facebook.com/docs/whatsapp/
- Meta WhatsApp Cloud API: https://developers.facebook.com/docs/whatsapp/cloud-api/
- Meta WhatsApp Business Management API: https://developers.facebook.com/docs/whatsapp/business-management-api/
- LangGraph: https://docs.langchain.com/oss/python/langgraph/overview
- LangChain: https://docs.langchain.com/
- FastAPI: https://fastapi.tiangolo.com/
- PostgreSQL Row Security: https://www.postgresql.org/docs/current/ddl-rowsecurity.html
- pgvector: https://github.com/pgvector/pgvector
- MCP documentation: https://modelcontextprotocol.io/
- n8n documentation: https://docs.n8n.io/
- Razorpay Subscriptions: https://razorpay.com/docs/payments/subscriptions/
- AWS Secrets Manager: https://docs.aws.amazon.com/secretsmanager/
- AWS RDS for PostgreSQL: https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/CHAP_PostgreSQL.html

---

**End of blueprint.**
