# 0009: One person holds a conversation, and the assistant yields to them

**Status:** accepted (Sprint 8)

**Context:** Staff have to see conversations and answer them while the assistant is answering too.

**Decision:**
- `status` says who answers. `human_required` and `human_active` (and finished ones) get nothing from the assistant.
- Every change locks the conversation row. The assistant holds the same lock while it checks and writes its reply,
  so a takeover cannot slip between the two.
- A reply takes the conversation. Others are refused until someone with `conversations.assign` moves it. An assignee
  who left the team blocks nobody.
- Typed replies only within 24 hours of the customer's last message. Templates are not offered from the inbox.
- Resolving ends the conversation; the next message starts a new one.
- Handoffs by the assistant email everyone who may reply. The email names no customer and quotes nothing.
- The screen polls every 5 seconds.

**Consequences:** The email is best effort: if the queue is down when the handoff happens it is not sent, and the
inbox is the record. A message queued by the assistant just before a takeover is still delivered. Handing back does
not answer messages that arrived meanwhile. No conversation summary or response-time figures yet.
