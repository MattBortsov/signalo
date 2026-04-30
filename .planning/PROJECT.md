# TG Vacancy Monitor

## What This Is

Self-hosted Telegram job alert system built on an existing megaparser codebase (FastAPI + async SQLAlchemy + PostgreSQL + Telethon). The system monitors selected Telegram channels for job postings, classifies and normalizes vacancies using a hybrid rule-based + LLM pipeline (Gemini 2.5 Flash Lite), matches them against user subscriptions, and delivers only relevant vacancies via a Telegram bot (aiogram 3.x). Admins manage sources; any Telegram user can register, configure filters, and receive personal alerts.

## Core Value

Users receive only the vacancies that match their personal filters — no noise, no duplicates, never the same posting twice.

## Requirements

### Validated

- ✓ Telethon user-client login (phone/QR) — existing
- ✓ Source channel management (add/remove channels) — existing
- ✓ Raw message ingestion from Telegram channels — existing
- ✓ PostgreSQL persistence via async SQLAlchemy — existing
- ✓ Docker Compose deployment — existing
- ✓ Source + RawMessage ORM models with cross-channel deduplication — Validated in Phase 01: schema-and-ingestion
- ✓ Admin-only channel source management (CRUD API + backfill endpoint) — Validated in Phase 01: schema-and-ingestion
- ✓ Telethon ingestion core with flood-wait handling and structured logging — Validated in Phase 01: schema-and-ingestion
- ✓ Background polling loop wired into FastAPI lifespan — Validated in Phase 01: schema-and-ingestion

### Validated

- ✓ Hybrid vacancy classification: rule-based prefilter + Gemini extraction for ambiguous messages — Validated in Phase 02: classification-pipeline
- ✓ Structured vacancy normalization: title, company, seniority, work format, location, salary, skills, contact — Validated in Phase 02: classification-pipeline
- ✓ Cross-channel deduplication by fingerprint (company + title + first 300 chars + contact) — Validated in Phase 02: classification-pipeline
- ✓ Admin-only GET /api/vacancies endpoint with status filter, pagination — Validated in Phase 02: classification-pipeline

### Active
- [ ] User registration and onboarding via Telegram bot (aiogram 3.x)
- [ ] User filter profiles: include/exclude keywords, skills, location, remote/hybrid/office, seniority, salary floor
- [ ] Multiple saved subscriptions per user with pause/resume
- [ ] Matching engine: must-have filters + weighted scoring
- [ ] Instant delivery mode: alert on new match
- [ ] Digest delivery mode: aggregated by schedule (1–4x/day)
- [ ] Delivery deduplication via deliveries table (no double-sending)
- [ ] Background jobs: classification, matching, digest dispatch
- [ ] FastAPI REST API (backend only, no frontend in v1)

### Out of Scope

- React/Vite frontend — deferred to v2; API-first for now
- User-submitted channel suggestions — admin-only in v1 to control quality
- Real-time chat or comments — not core to vacancy delivery
- Mobile app — web-first later
- OAuth / social login — Telegram bot handles identity
- Video/media parsing beyond metadata — text content is sufficient

## Context

**Existing codebase:** `megaparser-main/` — FastAPI backend with `telegramclient.py` (Telethon session management), `models.py` (SQLAlchemy), `routers/` (channels, messages, auth), `botpublisher.py` (raw Bot API delivery). The ingestion pipeline already works; the domain layer needs to shift from generic "posts" to "vacancies" with classification and user subscription logic layered on top.

**Architecture pivot:** Keep Telethon ingestion as-is. Replace `botpublisher.py` with aiogram 3.x bot process. Add vacancy normalization, subscription, matching, and delivery layers as new modules without breaking existing channel management.

**LLM provider:** Gemini 2.5 Flash Lite via `google-generativeai` SDK. Provider abstracted behind a `LLMClient` interface so it can be swapped via env config.

**Background processing:** Existing project has async background approach via FastAPI lifespan/asyncio tasks. Extend with APScheduler or asyncio task groups for polling, classification, matching, digest jobs.

**Target users:** Public Telegram bot — any user can register. Admin is a fixed set of Telegram user IDs in env config.

## Constraints

- **Tech stack**: FastAPI, SQLAlchemy async, Alembic, PostgreSQL, Telethon, aiogram 3.x, Gemini API — no major stack changes
- **Deployment**: Docker Compose (local/VPS) — must work with `docker-compose up`
- **LLM cost**: Gemini Flash Lite only for messages that pass rule-based prefilter, not every message
- **No frontend v1**: API only, no React build required to run the system
- **Telegram rate limits**: Telethon polling must respect MTProto limits; Bot API delivery must respect 30 msg/sec per bot

## Key Decisions

| Decision | Rationale | Outcome |
|----------|-----------|---------|
| Migrate botpublisher.py → aiogram 3.x | FSM needed for multi-step filter setup UX; raw Bot API too verbose for conversation flows | — Pending |
| Hybrid classification (rule-based + Gemini) | Reduces LLM calls ~70-80%, lowers cost, faster for obvious cases | — Pending |
| Admin-only channel management | Quality control; avoids spam/malicious sources from public users | — Pending |
| Gemini 2.5 Flash Lite for LLM extraction | Cost-effective, fast, structured output support | — Pending |
| API-first (no frontend v1) | Ship working pipeline faster; admin management via API + future UI | — Pending |
| fingerprint deduplication | Prevent same vacancy appearing twice from different channels | — Pending |

---
*Last updated: 2026-04-30 after Phase 02 (classification-pipeline) complete*
