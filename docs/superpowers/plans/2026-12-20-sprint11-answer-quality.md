# Sprint 11: Answer Quality

**Spec:** blueprint sections 18 (Sprint 11), 19.3, 11. **Branch:** `sprint11`.

**Decided by the user (2026-12-20):** a second model call grades answers and the super admin can overrule it; test
questions are written and run by the super admin; no integration this sprint.

## Global Constraints
- Test sets and runs are tenant data: forced row-level security.
- A test run creates no conversation, message, agent run or counted conversation, and never delays live replies for
  longer than one question.
- Customer messages never appear on platform screens; documents are untrusted input to both models.

## Rulings
- The decision gains `knowledge` (`answered`, `not_found`, `not_applicable`). Handoffs, action requests, complaints,
  sensitive topics and failures are never "unanswered".
- Runs always use the platform's shared key and are left out of the business's usage figures.
- A run copies its questions, so later edits do not change old results. One job per question, one running run per
  business, at most 50 questions.
- The run screen shows the assistant's replies, the excerpts and file names to the super admin.
- Single questions only. Retrieval defaults are not changed without a real measured run.

## Measures (no single score)
Passed per expected behaviour (`answer`, `clarify`, `decline`, `dont_know`, `handoff`); unsupported-claim rate
(unsupported / answers that make claims); don't-know count; handoff precision and recall; decline accuracy; expected
document found; tokens and latency.

## Review Focus
- An existing assistant keeps answering after the decision schema changes (needs one real call).
- A business never sees another's unanswered questions or any evaluation route.
- The grader is not asked about the business's own canned replies.

## Tasks (failing tests first, then implement, check, commit)
1. **Signal and unanswered list:** `knowledge` on the decision and `agent_runs`; `GET /knowledge/unanswered` and
   dismiss; count on the overview.
2. **Evaluation:** tables, `services/evaluation.py`, job `eval.case`, platform routes for cases, runs and overrides.
3. **Screens:** super admin "Answer quality" per business; business "Questions it couldn't answer".
4. **Docs and live check:** ADR, runbook, README; rebuild; one real test call.

## Not in this sprint
n8n, MCP, chunking and retrieval tuning (needs the first real run), multi-turn evaluation.
