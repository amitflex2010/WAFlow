# 0004: Opaque access and refresh tokens

**Status:** accepted (Sprint 2)

**Context:** The blueprint asks for short-lived access tokens and a refresh lifecycle with revocation.

**Decision:** Random tokens in HttpOnly, SameSite=Lax cookies, stored only as hashes. Access lasts 15 minutes.
Refresh lasts 30 days and is replaced on every use; presenting an old one ends the session, except within 10 seconds
of its replacement, which is what two browser tabs do. State-changing requests from other origins are refused.

**Consequences:** No signing key to manage and revocation is immediate, at the cost of one lookup per request.
A non-browser client would need its own way to carry tokens.
