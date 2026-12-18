# Sprint 1: Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** A clean clone starts the whole local stack with documented commands, and CI fails on lint or test errors.

**Architecture:** Modular monolith laid out as in blueprint section 5: `apps/api` (FastAPI, Celery worker, Alembic), `apps/web` (React), `infra/docker`. Docker Compose runs PostgreSQL, Redis, migrate, api, worker and web.

**Tech Stack:** Python 3.13, FastAPI, SQLAlchemy 2, Alembic, Celery, PostgreSQL 17 with pgvector, Redis 7, Node 24, React 19, TypeScript, Vite, Biome, ruff, mypy, pytest, vitest.

**Spec:** `WAFlow_AI_Implementation_Blueprint.md`, sections 5, 6.7, 17 and 18 (Sprint 1).

## Global Constraints

- Branch `sprint1`; stage files by name; never `docker compose down -v` on the dev volume.
- Compose project `name: waflow`. Host ports, bound to 127.0.0.1 only: web 5200, api 8020, PostgreSQL 5450, Redis 6400.
- Image `pgvector/pgvector:pg17`.
- Roles: `waflow_owner` runs migrations and owns the schema; `waflow_app` serves the app (NOSUPERUSER NOBYPASSRLS, owns nothing). Databases `waflow` and `waflow_test`.
- Compose refuses to start without the passwords (`${VAR:?message}`). No real secrets in git.
- Migration tests run against `waflow_test` only.
- All API routes under `/api/v1`, except `/health/live` and `/health/ready`.
- n8n is Sprint 7. The scheduler is Celery Beat inside the worker (`-B`) until it needs its own process.

## Review Focus

- Database or Redis down: readiness answers 503 naming the failed check, not 200 or a hang (Task 1).
- The app role must not be able to create or drop tables (Task 2).
- Request logs must not contain headers, query strings or bodies (Task 1).
- Missing `.env`: compose stops with a clear message (Task 3).
- API down: the web page says so and does not stay on "loading" (Task 4).

---

### Task 1: API skeleton with health and logging

**Files:** Create `apps/api/{requirements.txt,requirements-dev.txt,pyproject.toml}`, `apps/api/app/{main.py,core/config.py,core/db.py,core/logging.py,middleware/request_log.py,api/health.py}`, `apps/api/tests/{conftest.py,test_health.py,test_logging.py}`.

**Interfaces:** `settings` (`database_url`, `owner_database_url`, `redis_url`); `get_db()`; `app.main:app`. `GET /health/live` -> `{"status": "ok"}`; `GET /health/ready` -> `{"database": bool, "redis": bool}`, 503 if any is false.

- [ ] Failing tests: live 200; ready 200 with both true; database down -> 503 `database: false`; Redis down -> 503 `redis: false`; a request with a query string and `Authorization` header leaves neither in the log, and the response has `X-Request-ID`.
- [ ] Implement; commit `feat: API skeleton with health checks and request logging`.

### Task 2: Database roles, first migration

**Files:** Create `apps/api/alembic.ini`, `apps/api/migrations/{env.py,script.py.mako,versions/0001_baseline.py}`, `infra/docker/postgres-init.sh`, `apps/api/tests/test_migrations.py`.

**Interfaces:** migration `0001` creates extensions `vector` and `btree_gist` (the latter for Sprint 7 booking conflicts) if the owner may, else the init script creates them; and default privileges so tables the owner creates later are usable by `waflow_app`.

- [ ] Failing tests: upgrade head, downgrade base, upgrade head on `waflow_test`; `vector` extension present; `waflow_app` is not superuser, lacks BYPASSRLS, and `CREATE TABLE` is refused; a table created by the owner is readable and writable by the app role.
- [ ] Implement; commit `feat: database roles and baseline migration`.

### Task 3: Docker Compose stack and worker

**Files:** Create `docker-compose.yml`, `.env.example`, `.dockerignore`, `infra/docker/api.Dockerfile`, `apps/api/app/workers/celery_app.py`, `apps/api/tests/test_worker.py`.

**Interfaces:** services `postgres, redis, migrate, api, worker, web` (web added in Task 4), and `test` under profile `test`; task `system.ping` returns `"pong"`. Celery uses Redis databases 1 and 2.

- [ ] Failing test: `ping` returns `"pong"` and the app is configured from `redis_url` settings.
- [ ] Implement with health checks for postgres, redis, api and worker.
- [ ] Verify: `docker compose config` without `.env` fails naming the variable; `up -d --wait` is healthy; a ping sent through the broker returns `pong`; `docker compose run --rm test` passes.
- [ ] Commit `feat: docker compose stack and worker`.

### Task 4: Web shell

**Files:** Create `apps/web/{package.json,tsconfig.json,vite.config.ts,biome.json,index.html}`, `apps/web/src/{main.tsx,App.tsx,App.test.tsx,styles.css,test-setup.ts}`, `infra/docker/web.Dockerfile`.

**Interfaces:** `App` calls `/health/ready` through the Vite proxy and shows each check.

- [ ] Failing tests: all checks up shows "API ready"; a 503 names the failed check; a network error shows "API unreachable".
- [ ] Implement; `npm run lint`, `npm run build`, `npm test` pass; stack serves the page on 5200.
- [ ] Commit `feat: web shell showing API health`.

### Task 5: Lint, types, CI and documentation

**Files:** Create `.github/workflows/ci.yml`, `docs/architecture/`, `docs/decisions/0001-modular-monolith.md`, `0002-tenancy-and-rls.md`, `0003-queueing.md`; modify `README.md`, `pyproject.toml`.

- [ ] `ruff check`, `ruff format --check`, `mypy app` and the web lint pass.
- [ ] CI: backend job (pgvector and Redis services, roles from `postgres-init.sh`, lint, types, tests) and web job (lint, build, test).
- [ ] README: setup, run, test, ports. Verify by following it from a fresh clone into the scratchpad.
- [ ] Commit `docs: setup guide, decision records and CI`.

## Deferred

- ADRs for agent state and provider integration: Sprints 5 and 3.
- Production images, TLS and secrets manager: Sprint 12.
