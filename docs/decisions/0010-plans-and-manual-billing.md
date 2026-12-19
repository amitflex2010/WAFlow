# 0010: Payments are recorded by hand, and the limit hands chats to people

**Status:** accepted (Sprint 10)

**Context:** The super admin creates every business. Online checkout needs a payment provider account that is not set
up yet.

**Decision:**
- The super admin records each payment; that is what starts or extends a plan. A reference counts once. Businesses can
  only read. Razorpay can later record the same payments from verified webhooks.
- The unit is the AI conversation: counted once per month of the plan, when the assistant is about to answer it.
- At the limit, or after the plan ends, chats not yet counted go to staff. Counted ones continue, unless the plan
  ended. The business is never charged for extra use.
- A business that has never had a plan has no limit.
- All plan checks are in `services/billing.py`. A counter row per business and month is what makes the last place go
  to one chat only.

**Consequences:** Nothing is collected automatically. Records are receipts, not tax invoices. A conversation is counted
even if the model then fails. Refunding takes the months back but does not undo conversations already counted. Changing
a plan's price or limits applies at once to every business on it. Meta's message charges are shown only as counts.
