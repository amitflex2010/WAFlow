# 0007: An information-only assistant, deciding in a graph with no side effects

**Status:** accepted (Sprint 5)

**Context:** Each business wants WhatsApp questions answered from information it provides. The owner decided on
2026-12-19 that the assistant books nothing, which narrows the blueprint.

**Decision:**
- The assistant only gives information. Requests to do something get a fixed "information only" message, whatever
  the model wrote. Complaints and sensitive matters go to a person.
- A LangGraph graph only decides. Loading and writing happen around it, so no transaction is open while the model
  thinks and the test route cannot send anything.
- One `agent_runs` row per inbound message. Before writing, the run checks again: a newer message, a person taking
  over or an opt-out drops the reply.
- One strict-JSON call to OpenAI Chat Completions, behind `integrations/llm`, with `store: false`.
- Prompt versions cannot be changed; activating picks one, and every usage row records it.

**Data:** the business's instructions and information and recent message text are sent to OpenAI. Names and phone
numbers are not added by us, but whatever a customer types is in the text.

**Consequences:** The model can still state something wrong. The rules limit it to the given facts; they cannot
prove it kept to them. There is no retrieval from documents until Sprint 6.
