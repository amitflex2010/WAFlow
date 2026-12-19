# Export, delete and keep customer data

Chat messages and staff notes are deleted after `MESSAGE_RETENTION_DAYS` (365). Raw WhatsApp events lose their
content after `EVENT_RETENTION_DAYS` (30). This runs daily. Contacts, conversations, usage counts, payments, audit
records, documents and test runs stay until the business is deleted. Usage screens count only what still exists.

Export everything a business has, as JSON (no passwords, tokens or keys; uploaded files are not in it):

```bash
docker compose run --rm -T migrate python -m app.cli export-tenant SLUG > SLUG.json
```

Delete a business for good. It must be cancelled first, and there is no undo except a backup:

```bash
docker compose exec postgres psql -U postgres -d waflow -c "update tenants set status = 'cancelled' where slug = 'SLUG'"
docker compose run --rm migrate python -m app.cli delete-tenant SLUG --confirm SLUG
```

People's accounts and the audit trail remain. Backups made earlier still hold the data until they are removed.
