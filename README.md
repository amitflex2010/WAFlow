# WAFlow AI

Multi-tenant WhatsApp automation platform for SMEs, starting with salons.
The product and sprint plan are in [the blueprint](WAFlow_AI_Implementation_Blueprint.md).

**Status:** Sprint 5. Businesses can register, sign in and manage their team, isolated from each other.
A WhatsApp number can be connected (see
[the runbook](docs/runbooks/connect-whatsapp.md)), incoming messages are kept as
conversations, and messages are sent through a queue with delivery statuses. An assistant can answer
from information you give it ([setup](docs/runbooks/set-up-the-assistant.md)). It gives information only: it does not
book anything. Customer messages it answers are sent to OpenAI.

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

## Platform administrator

Platform routes (`/api/v1/platform/...`) need an administrator, which only this command can create.
Register the account first, then:

```bash
docker compose run --rm migrate python -m app.cli grant-platform-admin you@example.com
```

`revoke-platform-admin` removes it.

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
