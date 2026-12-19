# Suspend and reactivate a business

On http://localhost:5200/admin, under the business, open **Suspend this business**, give a reason and confirm.

While suspended:
- Nothing is sent. Messages still queued fail as `tenant_suspended` and are **not** resent later.
- The assistant does not answer.
- Its team can sign in and read, but not change anything.
- Incoming WhatsApp messages are still received and kept.

**Reactivate** the same way. Both are recorded in the audit log with the reason. Customers who wrote meanwhile are not
answered automatically: check the inbox.
