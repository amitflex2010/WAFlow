# Connect a business's WhatsApp number

Meta changes its screens and rules; check the current
[Cloud API documentation](https://developers.facebook.com/docs/whatsapp/cloud-api/).

## Once, for the Meta app

1. Create a Meta developer app and add the WhatsApp product.
2. In `.env` set `META_APP_SECRET` (app settings) and `META_VERIFY_TOKEN` (a long random string you choose), then
   `docker compose up -d --wait`.
3. Give Meta a public HTTPS address that forwards to the API (port 8020). The callback is
   `/api/v1/webhooks/meta/whatsapp`; use the same verify token and subscribe to the `messages` field.
   A tunnel exposes your machine to the internet: use it only for development and close it afterwards.

## For each number

1. You need the business's slug, the WhatsApp Business Account ID, the phone number ID and an access token.
2. Run, and paste the token at the prompt (it is not shown and not kept in shell history):

```bash
docker compose run --rm migrate python -m app.cli connect-whatsapp SLUG --waba-id ID --phone-number-id ID
```

3. The command also subscribes your app to the business account. Without that, Meta sends no webhooks.

## When the token stops working

The account shows `token_invalid`. Run the same command again with a new token. The temporary token on Meta's
getting-started page expires within a day; use a system user token for anything longer.

## When messages are stuck or failed

- `GET /api/v1/platform/queue` (platform admin) counts events and outgoing messages by state.
- A conversation's history shows each message's status and Meta's error code.
- `outcome_unknown` means Meta may or may not have received it. Ask before sending again.
- Events in `failed` stay in `webhook_events` with an `error_code`.

## Checking

- Events for a number nobody has connected are stored with status `unresolved`.
- Test numbers can only message recipients you have added in the Meta dashboard.
- Outside 24 hours after the person's last message, only an approved template can be sent.
