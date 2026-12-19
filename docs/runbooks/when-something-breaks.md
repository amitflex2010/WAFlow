# When something breaks

Start at `/admin` > **Health** (what is up, what is waiting and for how long) and **Failed jobs** (which business,
what, and a code). Logs: `docker compose logs --tail 200 api worker`; every line of one message carries the same
`correlation_id`. Super admins are emailed when work waits 10 minutes or something fails 5 times in 15 minutes.

## Meta token expired or revoked

Signs: failed sends with `token_invalid`; the business sees "Meta rejected the access token".
Create a new token in Meta, then `/admin` > **Tenants** > the business > **Replace WhatsApp details**.
Messages that failed are not sent again: staff answer those chats from the inbox.

## No messages arriving (webhook outage)

1. `curl https://your-domain/health/ready` answers 200? If not, see the database below.
2. In the Meta app, check the webhook's callback address and that it is still subscribed to `messages`.
3. `401 invalid_signature` in the api log means `META_APP_SECRET` differs from the app's secret.

Meta retries refused deliveries for a while, and a repeated event is stored once.

## Queue backlog or worker gone

`/health/jobs` answers 503 when the worker has not run its schedule for 3 minutes.
`docker compose ps`, `docker compose logs --tail 200 worker`, then `docker compose restart worker`.
Nothing queued is lost: the database is the record, and a sweeper queues unfinished work again.
If it is only slow, raise `WORKER_CONCURRENCY` in `.env` and `docker compose up -d --wait worker`.
On a test machine a model taking 3 seconds gave about 0.3 replies a second with 2, and 1.2 with 8.

## Model (OpenAI) outage

Signs: assistant failures `unavailable`, `timeout`, `rate_limited` or `quota`. Customers get the fallback message and
their chat is handed to staff, who answer from the inbox. `quota` and `unauthorized` mean the key: add credit or
replace it. A handed-over chat stays with staff until they give it back.

## A document failed to process

The business sees it on its **Knowledge** list: **Index again**, or delete it and upload a text-based copy.
Scanned pictures without text cannot be read.

## A number is on the wrong business

`/admin` > **Tenants** > the wrong business > **Disconnect WhatsApp**, then **Replace WhatsApp details** on the right
one. Messages already received stay with the business that got them. Tell that business; if they must not keep
them, restore is not the answer, so record it as an incident and decide with them.

## Database lost or damaged

See [back up and restore](back-up-and-restore.md).

## Payments

Payments are recorded by hand, so there is nothing to reconcile with a payment provider. See
[take a payment](take-a-payment.md). Suspending and reactivating: [suspend a business](suspend-a-business.md).
