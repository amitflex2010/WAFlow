# Sprint 10: Plans, Manual Billing and Usage Limits

**Spec:** blueprint sections 18 (Sprint 10), 6.5, 7.6, 14. **Branch:** `sprint10`.

**Decided by the user (2026-12-20):** payments are recorded by the super admin (Razorpay later); at the limit, new
chats go to staff; start with the blueprint's three plans.

## Global Constraints
- Only super admin routes change plans, subscriptions or payments.
- Money is in minor units (paise). Never store card or bank credentials.
- Tenant tables have forced row-level security. Plan checks live in one service (`services/billing.py`).
- A record of money received is a "receipt", not a tax invoice.

## Rulings
- A business with no subscription has no limits (today's businesses keep working).
- An AI conversation is counted once per month window, when the assistant is about to answer it. Counted
  conversations keep getting answers after the limit; new ones go to staff. Counted even if the model then fails.
- Month windows run from the subscription's start; expiry is worked out on read. Expired or cancelled: allowance 0.
- Enforced: AI conversations and number of agents. One number per business already holds. Members and storage
  have no blueprint figures, so no limit.
- Usage comes from `llm_usage`, `messages` and the new counter; no separate `usage_records`.
- Recording a payment does not reactivate a suspended business.

## Review Focus
- Two chats taking the last place at once: exactly one gets it.
- The same payment reference recorded twice: one extension.
- A tenant owner on any billing write route: 403.
- Reaching the limit must not appear under Failed jobs.

## Tasks (failing tests first, then implement, check, commit)
1. **Data and limits:** migration 0009 (plans seeded, subscriptions, payments, usage_periods,
   counted_conversations); `services/billing.py` (`claim`, `record_payment`, `refund`, `cancel`, `summary`);
   check in `runtime._prepare`; agent limit; warning emails at 80% and 100%.
2. **API:** `GET /billing`; platform plans, tenant billing, payments, refund, cancel; plan and revenue in usage.
3. **Screens:** business "Plan and usage"; super admin Plans tab, payments per business, overview figures.
4. **Docs and live check:** ADR, runbook, README; rebuild; check on real data.

## Not in this sprint
Razorpay checkout, webhooks and signature checks (with their tests); pending and failed payments; GST invoices;
Meta's charges in money (only message counts are shown).
