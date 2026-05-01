# CLAUDE.md

**Signalo** — Telegram channel monitor. FastAPI backend + aiogram bot + Telethon ingestion. No frontend.

## Dev commands

```bash
# Infra
docker compose up db redis -d
docker compose --profile test up db_test -d   # test DB on port 15433

# Backend
.venv/bin/uvicorn backend.main:app --reload --port 8000

# Tests
.venv/bin/python3 -m pytest
.venv/bin/python3 -m pytest tests/test_sources_api.py -v
```

Always use `.venv/bin/python3`, never bare `python` or `pytest`.

## Structure

`backend/` — FastAPI (port 8000): routers, ingestion (poller + scheduler + telethon), deps, schemas.
`bot/` — aiogram bot (Phase 4+).
`shared/` — config, database (async engine), models (Source, RawMessage), logging.
`tests/conftest.py` — patches `shared.database.engine` with NullPool before any import.

All API responses: `{ "data": ..., "error": null }`.
Admin auth: `X-Admin-Id` header → checked against `ADMIN_USER_IDS`.
Alembic runs automatically at startup; config at `backend/alembic.ini`.

## My rules
- Avoid hardcoded values in code; prefer named constants, config, or env vars.
- No magic numbers or strings — extract them into constants/config.
- All repeated or changeable values must live outside business logic.
- Follow DRY, KISS, and YAGNI. Prefer reuse over duplication, centralize shared logic, and avoid premature abstraction.

## Pitfalls

- Signalo test DB uses host port 15433 by default to avoid SEOSmith's 5433.
- Always use `.venv/bin/python3 -m pytest`, system python3 has no pytest.
- Mock Telethon via `_build_client`, not `TelegramClient` (StringSession validates base64 first).
- NullPool in conftest is mandatory — without it asyncpg binds to wrong event loop.
