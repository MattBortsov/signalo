# TG Vacancy Monitor

Self-hosted Telegram job alert system. Polls public Telegram channels, classifies vacancies via a hybrid rule-based + Gemini pipeline, matches them against per-user filter profiles, and delivers the matches via a Telegram bot.

> **Phase 0 status:** Foundations laid — services skeletons exist, structured logging is in place, migrations auto-run on startup, and the admin bootstrap script is wired. Phase 1+ adds business logic.

## Stack

- **Backend** — FastAPI + uvicorn (port 8000)
- **Bot** — aiogram 3.x (long polling, no HTTP server)
- **Database** — PostgreSQL 16 (port 5432)
- **Cache + FSM** — Redis 7 (port 6379)
- **Migrations** — Alembic (auto-runs on backend startup)
- **Logging** — structlog → JSON to stdout/stderr (correlation IDs included)

## Quick Start

### 1. Configure env

```bash
cp .env.example .env
# Edit .env — fill in TELEGRAM_API_ID, TELEGRAM_API_HASH, TELEGRAM_BOT_TOKEN, ADMIN_USER_IDS
```

### 2. Start the dev stack (Postgres + Redis + Backend)

```bash
docker compose up -d
docker compose ps
# All services should show status "healthy"
```

Backend health check:
```bash
curl -f http://localhost:8000/health
# {"data":{"status":"ok"},"error":null}
```

Migrations have already run automatically — no manual `alembic upgrade head` needed.

### 3. Start the bot

```bash
docker compose --profile bot up -d
docker compose logs -f bot
```

### 4. Bootstrap a source channel

```bash
docker compose exec backend python manage.py seed --channel @your_channel
# Seeded channel: @your_channel
docker compose exec backend python manage.py seed --channel @your_channel
# Channel @your_channel already exists — skipping
```

## Tests

### Local install

```bash
pip install -r requirements-dev.txt
```

### Start the test DB (isolated profile, port 15433)

```bash
docker compose --profile test up -d db_test
DATABASE_URL=postgresql+asyncpg://postgres:changeme@localhost:15433/tgmonitor_test pytest tests/ -v
```

### Run the unit-only subset (no DB needed)

```bash
pytest tests/test_config.py tests/test_logging.py tests/test_error_handler.py tests/test_health.py -v
```

## Operator Commands

| Command | Purpose |
|--------|---------|
| `docker compose up -d` | Start dev stack (db, redis, backend) |
| `docker compose --profile bot up -d` | Start the bot |
| `docker compose --profile test up -d db_test` | Start the isolated test DB |
| `docker compose exec backend python manage.py seed --channel @x` | Add a source channel |
| `docker compose logs -f backend` | Tail backend JSON logs |
| `docker compose down` | Stop everything |

## Environment Variables

See `.env.example` for the full list. Required for full operation:

| Var | Purpose |
|-----|---------|
| `DATABASE_URL` | `postgresql+asyncpg://...` (Postgres async DSN) |
| `TEST_POSTGRES_PORT` | Host port for the isolated test Postgres (`15433` by default) |
| `REDIS_URL` | `redis://redis:6379/0` |
| `TELEGRAM_API_ID` / `TELEGRAM_API_HASH` | From https://my.telegram.org (Telethon, Phase 1) |
| `TELEGRAM_BOT_TOKEN` | From @BotFather (aiogram bot) |
| `ADMIN_USER_IDS` | Comma-separated Telegram user IDs (admins) |
| `OPERATOR_CHAT_ID` | Telegram chat ID for production error alerts |
| `ENV` | `development` (stderr only) or `production` (Telegram alerts) |
| `GEMINI_API_KEY` / `GEMINI_MODEL` | Phase 2 — leave empty in Phase 0 |

## Project Layout

```
.
├── shared/         # Shared package — config, db, models, logging
├── backend/        # FastAPI service + Alembic
│   ├── alembic/
│   ├── manage.py
│   └── main.py
├── bot/            # aiogram service
├── tests/
├── docker-compose.yml
├── .env.example
└── megaparser-main/  # Read-only reference codebase (do not modify)
```

## Phase Roadmap

See `.planning/ROADMAP.md`. Phases 1–6 build progressively on this foundation.
# signalo
