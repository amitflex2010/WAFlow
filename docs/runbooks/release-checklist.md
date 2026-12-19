# Release checklist

Nothing is deployed yet: the host is still to be chosen. Do these then.

## Server
- [ ] A domain and HTTPS in front of the web app and `/api` (Meta requires HTTPS for webhooks).
- [ ] Build the web app for production and serve the files; the Compose file runs development servers with reload.
- [ ] Set a Content-Security-Policy on the web pages.
- [ ] Do not publish the database or Redis ports.
- [ ] A deployment step that backs up, runs migrations, then restarts.

## Secrets and settings
- [ ] New, long, random database passwords and `ENCRYPTION_KEY`; keep one `ENCRYPTION_KEY` line only.
- [ ] `ENVIRONMENT=production` (the app then refuses development settings), `COOKIE_SECURE=true`,
      `APP_URL` and `ALLOWED_ORIGINS` set to the domain.
- [ ] A real mail service: `SMTP_*`, `MAIL_FROM`. Mail links break without it.
- [ ] Meta app secret, verify token and webhook address; an OpenAI key with a spending limit.
- [ ] Note that variables set in the shell win over `.env`: check what the running containers hold.
- [ ] Model prices (`*_PRICE_PER_MILLION`) from the provider's price list, to see cost per business.

## Watching and recovery
- [ ] An outside monitor on `/health/ready` and `/health/jobs`: a dead server or worker cannot email.
- [ ] Nightly backup copied off the server; one restore practised there.
- [ ] A support contact and who is called for an incident, written down.

## Before each business goes live
- [ ] Name and time zone set; number connected; a test message answered.
- [ ] Its admin has signed in and changed the temporary password.
- [ ] Documents show ready and are current; the [test questions](check-answer-quality.md) pass.
- [ ] Staff invited, and one handover tried from the inbox.
- [ ] Customers have agreed to be messaged; `stop` and `start` tried.
- [ ] Plan recorded and visible.
- [ ] Approved message templates, where it writes first or after 24 hours.
- [ ] Current Meta rules checked: opt-in, templates, the 24-hour window, business verification, pricing.
- [ ] Indian privacy and consumer requirements reviewed; OpenAI named to the business as a processor of its messages.
