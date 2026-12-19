# Sprint 5: Configurable LangGraph AI Runtime Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Each business configures an assistant that answers WhatsApp messages from its own facts, or hands over to a person.

**Architecture:** An inbound message creates one `agent_runs` row in the same transaction. A worker on the `ai` queue reads context, runs a side-effect-free LangGraph graph with no database transaction open, then re-checks and writes the reply to the existing outbound queue.

**Tech Stack:** As Sprint 4, plus `langgraph>=1.3,<2`. OpenAI Chat Completions over httpx behind our own interface.

**Spec:** `WAFlow_AI_Implementation_Blueprint.md`, sections 6.4, 7.4, 9, 14.3, 15.4 and 18 (Sprint 5).

## Global Constraints

- Branch `sprint5`; stage files by name; commit only after the checks exit 0.
- `OPENAI_API_KEY`, `LLM_MODEL` (required, no default), `LLM_REASONING_EFFORT` and `OPENAI_BASE_URL` are settings. Without a key and model no run is created.
- Requests use role `developer` for instructions, `max_completion_tokens`, strict `json_schema`, `store: false`; `temperature` and `reasoning_effort` only when configured.
- Keys, provider error text, message text and numbers never reach logs, errors or Redis. Task arguments are ids.
- No phone number or contact name is sent to the model.
- New tenant tables force row-level security. Permissions: `agents.read` (owner, admin, manager), `agents.manage` (owner, admin).

## Decisions

- The graph only decides: check control, decide (one strict-JSON call returning intent, action, reply, reason), validate. Loading and writing happen outside it, so the test endpoint runs the same graph and sends nothing. (The blueprint draws load and persist as nodes.)
- One call, not separate classify and answer calls: half the cost and latency.
- **The assistant only gives information** (user, 2026-12-19): no booking, now or later. A request to do something gets the configured `unsupported_message`, whatever the model wrote, and the assistant stays on. Complaints and sensitive matters get the handoff text.
- Handoff and failure send the configured text and set the conversation to `human_required`.
- No reply when: not text, `stop`/`start`, opted out, no phone number, older than 15 minutes, a person holds the conversation, or a newer message has arrived (`superseded`).
- At most 20 AI replies per conversation per hour, then handoff.
- Retried (3 attempts): rate limit, 5xx, timeout. Everything else fails at once.
- A person sending into an `ai_active` or `human_required` conversation makes it `human_active`.
- One active agent per tenant. Prompt versions never change; `activate` picks one.

## Review Focus

- A second message arrives while the model is being called: one reply, to the newest (Task 5).
- A person takes over during the call: the AI reply is dropped (Task 5).
- The model claims a booking is confirmed (Task 4).
- The provider is down or out of quota: handoff, and later messages are not blocked (Task 5).
- A contact with no phone number never blocks a conversation (Task 1).

---

### Task 1: Recipient guard

**Files:** `services/outbound.py`, `tests/test_outbound.py`. A queued message with no number fails as `no_recipient`.

### Task 2: LLM provider

**Files:** `integrations/llm/{base,openai}.py`, `core/config.py`, `tests/test_llm_openai.py`.

**Interfaces:** `generate_structured_output(messages, schema, name, max_tokens, model, temperature) -> Completion(data, model, input_tokens, output_tokens, latency_ms)`; `LLMError(code, retryable, input_tokens, output_tokens)`.

### Task 3: Schema

**Files:** `migrations/versions/0005_agents.py`, `models/tables.py`, `core/permissions.py`, `tests/conftest.py`, `tests/test_agent_schema.py`.

**Interfaces:** `agents`, `agent_prompt_versions` (insert only), `agent_runs` (unique inbound message), `llm_usage` (unique run and attempt); `pending_work` and `queue_metrics` include runs.

### Task 4: Graph

**Files:** `services/agent/{config,graph}.py`, `tests/test_agent_graph.py`.

**Interfaces:** `run_graph(AgentInput, llm) -> AgentOutput(action, reply_text, intent, handoff_reason, calls)`.

### Task 5: Runtime

**Files:** `services/agent/runtime.py`, `services/inbound.py`, `workers/tasks.py`, `workers/celery_app.py`, `docker-compose.yml`, `tests/test_agent_runtime.py`.

### Task 6: Agent and handoff routes

**Files:** `api/v1/agents.py`, `services/agents.py`, `schemas/agents.py`, `api/v1/conversations.py`, `tests/test_agents_api.py`. Routes of section 7.4 for agents (`/test` throttled and metered), and `POST /conversations/{id}/handoff`, `/resume-ai`.

### Task 7: Documentation and live check

ADR 0007 (customer text goes to OpenAI), README, `.env.example`, then `/agents/{id}/test` with the user's key.

## Deferred

- Retrieval (Sprint 6), tools and booking (Sprint 7), inbox and assignment (Sprint 8), screens (Sprint 9), token budgets per plan (Sprint 10), `agent_capabilities` (Sprint 7).
