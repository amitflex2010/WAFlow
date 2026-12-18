# 0006: PostgreSQL holds pending work; Celery carries ids

**Status:** accepted (Sprint 4)

**Context:** Meta retries webhooks, sends statuses in any order, and offers no idempotency key that we have
confirmed for sends. Redis and workers can stop at any time.

**Decision:**
- A webhook is committed before anything is queued. A job is only a pointer; every 30 s a sweeper re-queues what
  is older than a minute and unfinished.
- Jobs are safe to run twice: row and advisory locks, and unique provider message ids.
- Sending is **at most once**. A message is marked `sending` before Meta is called; if the outcome is unknown it
  becomes `failed` / `outcome_unknown`. Connect failures, 5xx and rate limits are retried, five attempts at most.
- One sender per conversation, oldest first. A message waiting to retry holds back the ones after it.
- History is ordered by the customer's timestamp, not by processing order.
- Sends to a contact who wrote `stop` or `unsubscribe` are refused; `start` reverses it.

**Consequences:** Someone has to look at `outcome_unknown` messages before resending. A worker lost mid-send costs
one message, never a duplicate.
