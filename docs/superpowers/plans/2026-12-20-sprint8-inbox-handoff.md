# Sprint 8: Inbox and Human Handoff

**Spec:** blueprint section 18 (Sprint 8), sections 12 and 7.5. **Branch:** `sprint8`.

**Goal:** staff see conversations, take them over, reply, add notes, resolve them and hand them back to the assistant.

## Global Constraints
- Every query is tenant-scoped; new tables have forced row-level security.
- Once a person holds a conversation the assistant sends nothing into it.
- Free-text replies only within 24 hours of the customer's last message (WhatsApp rule).
- Notes are never sent to the customer and never given to the model.
- Emails, audit rows and logs carry no message text and no phone number.

## Decisions
- A reply takes the conversation (assigns the replier). Assigned to someone else: 409. Owner, admin and manager
  (`conversations.assign`) may reassign, to themselves included. Anyone who may reply may take or release their own.
- An assignee who is no longer an active member does not block anyone.
- Resolving ends the conversation; the customer's next message starts a new one that the assistant answers.
- Unread is a per-conversation count shared by the team, cleared when someone opens it.
- Staff are emailed when the assistant hands a conversation over, not when a person takes it.

## Review Focus
- Takeover while the model is thinking: nothing from the assistant goes out and the status stays with the person.
- Two people reply at once: one wins, the other is told who has it.
- Reply after the 24-hour window, to an opted-out contact, or with the number disconnected: refused with a reason.
- A send that fails shows as failed in the thread.
- Another tenant's conversation, note or staff id is never readable or assignable.

## Tasks (failing tests first, then implement, check, commit)
1. **State:** migration 0008 (`conversations.handoff_reason`, `handoff_at`, `unread_count`; `conversation_notes`);
   handoff reason recorded by the assistant and by staff; unread counted on inbound; takeover race fixed by locking
   the conversation row in the assistant's write.
2. **API:** list with `status`, `assigned` (`me`|`none`), `q`, `limit`, `offset`; detail with messages and notes;
   `reply`, `assign`, `resolve`, `read`, `notes`; `GET /conversations/staff`; audit events.
3. **Notification:** job `notify.handoff` emails active members who may reply.
4. **Screen:** `/inbox` with filters, search, thread, reply box, assignment, take over / resume / resolve, notes,
   refreshed every 5 seconds.
5. **Docs and live check:** ADR 0009, runbook, README; rebuild; load the screen.

## Not in this sprint
Conversation summary, response-time metrics, the Customers screen and `/contacts`.
