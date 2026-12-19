# Add a tenant

Only the super admin can create a business. There is no public sign-up.

## The super admin account

New installation:

```bash
docker compose run --rm migrate python -m app.cli create-super-admin you@example.com "Your Name"
```

An account that already exists:

```bash
docker compose run --rm migrate python -m app.cli grant-platform-admin you@example.com
```

`revoke-platform-admin` removes it.

## Adding a tenant

Open http://localhost:5200/admin. Enter the business, its admin's name, email and a temporary password, and, if you
have them, the WhatsApp business account ID, phone number ID and access token. Give the admin the password yourself:
it is not emailed. They must change it at first sign-in.

If Meta refuses the WhatsApp details the tenant is still created; correct them under **Connect WhatsApp** on that tenant.
To disconnect or check a number, see [connect-whatsapp.md](connect-whatsapp.md).

A forgotten temporary password: **Set a new temporary password** on the tenant. It signs that admin out.
