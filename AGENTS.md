# AGENTS.md

## Stack
- Python + FastAPI backend
- aiogram bot + Telethon ingestion
- SQLAlchemy asyncio + asyncpg + Alembic
- PostgreSQL 16 + Redis 7
- Google GenAI client + structlog

## Key dirs
- `backend/app/` — FastAPI routers, models, schemas, services
- `backend/alembic/versions/` — migration files
- `bot/` — aiogram handlers and bot logic
- `megaparser-main/` — reference code, read-only

## Key files
- `docker-compose.yml` — service graph for db, redis, backend, bot, and test database.
- `.env.example` — environment variable names for DB, Redis, Telegram, Gemini, logging, poller.
- `backend/requirements.txt` — backend runtime dependencies.
- `bot/requirements.txt` — Telegram bot runtime dependencies.
- `requirements-dev.txt` — pytest, pytest-asyncio, fakeredis, and combined dev deps.
- `backend/alembic.ini` — Alembic migration configuration.
- `pytest.ini` — pytest discovery, asyncio mode, loop scope, and pythonpath.

## Architecture
The backend is a FastAPI service backed by PostgreSQL and Redis. The bot runs as a separate aiogram long-polling service and depends on the backend and Redis. Telegram ingestion/classification dependencies live on the backend side, while the isolated `db_test` profile provides a disposable Postgres for tests.

## Dev rules
- Off-limits: `.git/`, `.venv/`, `.pytest_cache/`, `.mypy_cache/`, `__pycache__/`, `node_modules/`, `dist/`, build/cache outputs.
- Migrations: Alembic via `backend/alembic.ini`.
- Tests: pytest; run one test with `python3 -m pytest tests/path_to_test.py::test_name`.
- Async tests: pytest-asyncio uses `asyncio_default_fixture_loop_scope = session`.
- Treat `megaparser-main/` as reference material; do not modify unless explicitly asked.

## Ports
- `5432:5432` — development PostgreSQL.
- `6379:6379` — Redis.
- `8000:8000` — FastAPI backend.
- `15433:5432` — test PostgreSQL profile, configurable via `TEST_POSTGRES_PORT`.
