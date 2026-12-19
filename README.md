# WAFlow AI

Generic multi-tenant, AI-powered WhatsApp automation platform.
The product and sprint plan are in [the blueprint](WAFlow_AI_Implementation_Blueprint.md).

**Status:** Sprint 12: hardened and ready to deploy; not deployed yet ([release checklist](docs/runbooks/release-checklist.md)). A super admin [adds each business](docs/runbooks/add-a-tenant.md); its admin signs in, manages
the team, uploads documents and switches on an assistant that answers WhatsApp customers from them
([setup](docs/runbooks/set-up-the-assistant.md)). Businesses are isolated from each other. There is no public sign-up.
A WhatsApp number is connected as in [the runbook](docs/runbooks/connect-whatsapp.md). The assistant gives information
only: it does not book anything. Staff watch, take over and answer conversations in the
[inbox](docs/runbooks/use-the-inbox.md). Customer messages and document text are sent to OpenAI.

## Setup

Needs Docker with Compose. Nothing else has to be installed.

```bash
cp .env.example .env
docker compose up -d --build --wait
```

| What | Address |
|---|---|
| Web | http://localhost:5200 |
| API docs | http://localhost:8020/docs |
| Liveness / readiness | http://localhost:8020/health/live, `/health/ready` |
| Development mail (invitations, password resets) | http://localhost:8040 |
| PostgreSQL | localhost:5450 |
| Redis | localhost:6400 |

`docker compose logs -f api worker` follows the logs. `docker compose down` stops the stack and keeps the data.

Open the web address as `localhost`, not `127.0.0.1`: requests from other origins are refused.
If you copied `.env` before Sprint 2, add the new lines from `.env.example`.

## Super admin

Platform routes (`/api/v1/platform/...`) and the `/admin` screen need a super admin, which only a command can create.
See [add a tenant](docs/runbooks/add-a-tenant.md).

## Uploaded documents

Kept in the `uploads` Docker volume. Back it up with the database; `docker compose down -v` deletes both.

## Running the platform

The `/admin` screen has tenants, an overview of each business's use, failed jobs and system health. It can
[suspend a business](docs/runbooks/suspend-a-business.md) and disconnect its number. Businesses are put on plans and
their [payments recorded](docs/runbooks/take-a-payment.md); there is no online checkout yet. Answer quality is
[measured with test sets](docs/runbooks/check-answer-quality.md).

## Operations

[When something breaks](docs/runbooks/when-something-breaks.md), [back up and restore](docs/runbooks/back-up-and-restore.md),
[customer data](docs/runbooks/customer-data.md) (retention, export, deletion) and
[drills](docs/runbooks/run-the-drills.md) (load, outages, restore).

## WhatsApp settings

`ENCRYPTION_KEY`, `META_APP_SECRET` and `META_VERIFY_TOKEN` in `.env`; see `.env.example`.

## Tests and checks

```bash
docker compose run --rm test                       # backend tests, on the waflow_test database
docker compose run --rm test sh -c "ruff check . && ruff format --check . && mypy app migrations tests"
docker compose exec web sh -c "npm run lint && npm run build && npm test"
```

## Database changes

The `migrate` service applies migrations on every start. To run them again: `docker compose run --rm migrate`.

`waflow_owner` owns the schema and runs migrations. The application connects as `waflow_app`, which owns nothing
and cannot bypass row-level security. These roles are created by `infra/docker/postgres-init.sh`, which only runs
on an empty database volume.

## After changing dependencies

- Python: `docker compose build api`, then `docker compose up -d --wait`.
- Web: `docker compose up -d --build --wait --renew-anon-volumes`.

## Layout

- `apps/api` FastAPI application, Celery worker, Alembic migrations, tests
- `apps/web` React and TypeScript
- `infra/docker` Dockerfiles and database initialisation
- `docs` architecture, decisions and sprint plans
