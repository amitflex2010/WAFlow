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

3. Make sure the app is subscribed to the business account in Meta, or no webhooks arrive.

## When the token stops working

The account shows `token_invalid`. Run the same command again with a new token. The temporary token on Meta's
getting-started page expires within a day; use a system user token for anything longer.

## Checking

- Events for a number nobody has connected are stored with status `unresolved`.
- Test numbers can only message recipients you have added in the Meta dashboard.
- Outside 24 hours after the person's last message, only an approved template can be sent.
