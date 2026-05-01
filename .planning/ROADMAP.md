# Roadmap: TG Vacancy Monitor

## Overview

Seven phases move from nothing to a fully operational vacancy alert system. Phase 0 establishes the operational baseline — env contract, Docker Compose with healthchecks, structured logging, error reporting, and admin bootstrap — so that every subsequent phase inherits a consistent, observable foundation. Phase 1 wires the Telethon ingestion pipeline with full observability. Phase 2 adds the hybrid classifier and vacancy normalization layer. Phase 3 adds users, subscription filters, and the matching engine. Phase 4 delivers the aiogram bot UX and the instant delivery happy path. Phase 5 adds dispatcher reliability (rate limiting, 429 handling, digest mode, idempotency). Phase 6 connects all background jobs via APScheduler and completes operational hardening. Each phase produces a self-contained, verifiable capability before the next begins.

## Phases

**Phase Numbering:**
- Integer phases (0, 1, 2, ...): Planned milestone work
- Decimal phases (2.1, 2.2): Urgent insertions (marked with INSERTED)

Decimal phases appear between their surrounding integers in numeric order.

- [x] **Phase 0: Foundations** - Env contract, Docker Compose profiles with healthchecks, structured logging baseline, error reporting, admin bootstrap, test DB profile
- [x] **Phase 1: Schema & Ingestion** - PostgreSQL schema, Alembic migrations, Telethon poller wired end-to-end with per-job observability (completed 2026-04-29)
- [x] **Phase 2: Classification Pipeline** - Rule-based prefilter + Gemini extraction produces normalized vacancy records (completed 2026-04-29)
- [ ] **Phase 3: Subscriptions & Matching** - User registration, filter profiles, and matching engine writes to delivery_queue
- [ ] **Phase 4: Bot UX & Delivery API** - aiogram bot onboards users, FSM wizard, instant delivery happy path, vacancy card format
- [x] **Phase 5: Dispatcher Reliability** - Rate limiting, 429 retry/backoff, digest delivery mode, delivery idempotency
- [ ] **Phase 6: Scheduler & Hardening** - APScheduler jobs automate the full pipeline; system is production-ready

## Phase Details

### Phase 0: Foundations
**Goal**: Every service runs in Docker Compose with healthchecks, all secrets are managed through .env, structured JSON logging is in place, error traces reach the operator from day one, and admin bootstrap is scripted
**Depends on**: Nothing (first phase)
**Requirements**: INF-01, INF-02
**Success Criteria** (what must be TRUE):
  1. `docker-compose up` (dev profile) starts FastAPI, PostgreSQL, Redis, and bot container; all services pass their healthchecks before dependent services start
  2. `.env.example` documents every required environment variable; no secrets are hardcoded anywhere in the codebase
  3. All application logs emit valid JSON with `timestamp`, `level`, `service`, `correlation_id`, and `message` fields; logs are visible in `docker-compose logs`
  4. An unhandled exception in FastAPI or the bot produces a structured error trace with stack, context, and correlation ID (routed to Telegram operator chat or stderr in dev)
  5. A CLI command or migration seeds the first admin user and registers the first source channel so the system can be bootstrapped without manual DB writes
**Quality Gates**:
  - All service healthchecks pass (`docker-compose ps` shows healthy for every service)
  - Running `docker-compose --profile test up db` starts an isolated test-DB container used by integration tests
  - No secrets appear in `git grep` output across the repo
**Exit Artifacts**:
  - `.env.example` with all required variables documented
  - `docker-compose.yml` with dev/prod profiles and healthchecks for all services
  - Logging config (JSON formatter, correlation ID middleware)
  - Test DB Compose profile
  - Admin bootstrap script or Alembic seed migration
**Plans**: 1 plan

### Phase 1: Schema & Ingestion
**Goal**: The full data foundation exists and the Telethon ingestion pipeline runs continuously with per-job structured observability
**Depends on**: Phase 0
**Requirements**: INF-03, SRC-01, SRC-02, SRC-03, SRC-04, ING-01, ING-02, ING-03, ING-04
**Success Criteria** (what must be TRUE):
  1. Alembic migrations run automatically on startup and bring `sources` and `raw_messages` tables to current schema from a blank database
  2. Admin can add, activate, and deactivate a source channel via the API and see it persisted in the database
  3. Admin can trigger a manual backfill and see raw messages appear in `raw_messages` with correct `channel_id` and `telegram_message_id`
  4. System continuously polls active channels; sending the same message again does not create a duplicate raw record
  5. Telethon FloodWaitError is caught; poller resumes automatically after the wait interval without crashing
  6. Every poll cycle emits a structured log entry containing `job_run_id`, `channel_id`, `messages_fetched`, `duplicates_skipped`, and `retry_count`; FloodWait events are logged with `wait_seconds` and Telethon error traces include full stack context
**Quality Gates**:
  - Unit tests cover deduplication logic and FloodWait backoff behavior
  - Integration test: fresh DB + poller run produces expected raw_message rows; re-run produces no duplicates
  - `alembic downgrade -1` followed by `alembic upgrade head` completes without error
  - Idempotency check: running the poller twice against the same message range leaves row count unchanged
**Exit Artifacts**:
  - Alembic migration files for `sources` and `raw_messages`
  - Source and raw_message CRUD API (FastAPI routes)
  - Working Telethon poller with per-job structured logging, retry counters, and FloodWait event logging
**Plans**: 1 plan

### Phase 2: Classification Pipeline
**Goal**: Every new raw message is classified and, if it is a vacancy, a normalized vacancy record exists in the database
**Depends on**: Phase 1
**Requirements**: CLS-01, CLS-02, CLS-03, CLS-04, VAC-01, VAC-02, VAC-03
**Success Criteria** (what must be TRUE):
  1. A raw message that clearly is not a job post is classified NOT_VACANCY without calling Gemini
  2. An ambiguous message is sent to Gemini and produces a vacancy record with title, company, seniority, work_format, location, salary, skills, contact, and confidence_score populated where available
  3. A vacancy posted in two different channels appears as exactly one record in the `vacancies` table (fingerprint deduplication)
  4. A low-confidence extraction is stored with nullable fields rather than discarded
  5. Vacancy records carry a status field (new / active / archived / rejected) that can be inspected via the FastAPI API
**Quality Gates**:
  - Unit tests cover rule-based prefilter patterns and fingerprint collision logic
  - Integration test: same text submitted from two channels produces one vacancy row
  - Gemini provider is swappable via `GEMINI_MODEL` env variable with no code change
  - Idempotency check: classifying the same raw_message twice produces no duplicate vacancy
**Exit Artifacts**:
  - Classifier service (rule-based prefilter + Gemini extraction)
  - Vacancy schema and database migration
  - Deduplication logic (xxhash fingerprint)
  - Gemini extraction with field validator
**Plans**: 4 plans
Plans:
- [x] 02-01-PLAN.md — Schema foundation: Vacancy model, classification_status enum, migration 0003, google-genai + xxhash deps, Phase 2 settings
- [x] 02-02-PLAN.md — Rule-based prefilter (CLS-01): keyword + regex gate, multilingual, ≥75% rejection target
- [x] 02-03-PLAN.md — Gemini structured extraction (CLS-02..CLS-04) + xxhash fingerprint (VAC-02)
- [x] 02-04-PLAN.md — Classification job + scheduler loop + lifespan wiring + vacancies admin API

### Phase 3: Subscriptions & Matching
**Goal**: Users exist in the system with saved filter profiles, and new vacancies are matched against those profiles to produce delivery_queue entries
**Depends on**: Phase 2
**Requirements**: USR-01, USR-02, USR-03, SUB-01, SUB-02, SUB-03, SUB-04, MAT-01, MAT-02, MAT-03, MAT-04
**Success Criteria** (what must be TRUE):
  1. User can register via /start and have a persistent record in the `users` table identified by their Telegram user_id
  2. User can create a subscription with keyword, skill, location, work_format, seniority, and salary filters
  3. A new vacancy that matches a user's hard filters appears in `delivery_queue` with match metadata indicating which criteria fired
  4. A vacancy that fails an exclude_keyword or salary_min filter does not appear in that user's delivery_queue
  5. A vacancy already in `delivery_log` for a given user is never re-inserted into delivery_queue for that user
**Quality Gates**:
  - Unit tests cover each hard-filter rule (exclude_keywords, work_format, seniority, salary_min)
  - Integration test: matching job against seeded vacancies and subscriptions produces exactly the expected delivery_queue rows
  - Idempotency check: running the matching job twice against the same vacancy set leaves delivery_queue count unchanged
  - `(user_id, vacancy_id)` unique constraint verified at DB level
**Exit Artifacts**:
  - User and subscription models with migrations
  - Matching service with hard-filter SQL logic
  - delivery_queue write path
**Plans**: 3 plans
Plans:
- [ ] 03-01-PLAN.md — Schema foundation: User, Subscription, DeliveryQueue, DeliveryLog models + migration 0004 + matching loop config
- [ ] 03-02-PLAN.md — REST API: POST/DELETE /api/users + POST/GET/PATCH /api/users/{tg_id}/subscription (USR-01..03, SUB-01..04)
- [ ] 03-03-PLAN.md — Matching engine: hard-filter library + match_vacancies() job + asyncio loop wired into FastAPI lifespan (MAT-01..04)

### Phase 4: Bot UX & Delivery API
**Goal**: Users can configure their filters through the Telegram bot and receive a vacancy card within ~30 seconds of a match entering delivery_queue (instant mode happy path)
**Depends on**: Phase 3
**Requirements**: BOT-01, BOT-02, BOT-03, BOT-04, DEL-01, DEL-05
**Success Criteria** (what must be TRUE):
  1. User sends /start to the bot and is onboarded; /settings opens the FSM filter wizard with inline keyboards for multi-select fields and pre-populated current values
  2. /cancel exits any FSM state immediately; /pause and /resume toggle the subscription without losing filter data; /help and /stop work from any context
  3. FSM state survives a bot restart (RedisStorage); user resumes where they left off after bot redeploy
  4. User in instant mode receives a vacancy card within ~30 seconds of it entering delivery_queue; card shows title, company, work_format, seniority, salary (or "not specified"), skills, source channel link, and "Matched: {criteria}" line
**Quality Gates**:
  - Unit tests cover FSM transitions (/start → wizard → save, /cancel from mid-wizard)
  - Integration test: insert row into delivery_queue, assert bot sends correctly formatted card within 35 seconds
  - FSM state persistence verified: stop bot, restart, confirm user state is recoverable from Redis
**Exit Artifacts**:
  - aiogram bot with /start, /settings, /pause, /resume, /stop, /help, /cancel commands
  - FSM wizard with RedisStorage
  - Instant delivery dispatcher (happy path, no rate limiting yet)
  - Vacancy card formatter
**Plans**: 3 plans
Plans:
- [ ] 04-01-PLAN.md — Wave 0: delivery loop config + DeliveryQueue/Vacancy/RawMessage relationships + test stubs
- [ ] 04-02-PLAN.md — Bot FSM wizard + commands (/help, /stop, /digest, /cancel) + BOT-01..04 tests
- [ ] 04-03-PLAN.md — Vacancy card formatter + run_delivery_loop + main() wiring (DEL-01, DEL-05)

### Phase 5: Dispatcher Reliability
**Goal**: The delivery dispatcher handles load and Telegram API constraints correctly — rate limited, 429-resilient, digest-capable, and idempotent
**Depends on**: Phase 4
**Requirements**: DEL-02, DEL-03, DEL-04
**Success Criteria** (what must be TRUE):
  1. Dispatcher never exceeds 25 messages/second under burst load; token-bucket counter is observable in logs
  2. On a Telegram 429 error the dispatcher pauses the affected queue and retries after the `retry_after` interval without dropping any message
  3. User in digest mode receives a batched summary at their configured schedule (1–4x per day) without receiving any vacancy twice
  4. Delivering the same delivery_queue entry twice (e.g., after a crash) sends exactly one message to the user (idempotent delivery)
**Quality Gates**:
  - Unit test: token-bucket rejects the 26th send in a 1-second window
  - Integration test: inject a synthetic 429 response, assert message is retried and eventually delivered without duplication
  - Idempotency check: mark a delivery_queue entry as delivered, re-trigger dispatcher, assert no second Telegram send
**Exit Artifacts**:
  - Dispatcher with token-bucket rate limiter (≤25 msg/sec)
  - 429 retry/backoff handler
  - Digest delivery mode with schedule logic
  - Delivery idempotency guard (delivery_log unique constraint enforcement)
**Plans**: 3 plans
Plans:
- [x] 05-01-PLAN.md — Wave 0: migration 0006 (digest_schedule + retry_count) + Phase 5 settings + test stubs
- [x] 05-02-PLAN.md — Token bucket rate limiter + 429 retry / max-retries handling in _send_one (DEL-03, DEL-04)
- [x] 05-03-PLAN.md — Digest formatter + run_digest_loop + bot/main.py wiring (DEL-02)

### Phase 6: Scheduler & Hardening
**Goal**: All pipeline stages run automatically on schedule, the system handles load and errors gracefully, and it is ready for continuous production operation
**Depends on**: Phase 5
**Requirements**: JOB-01, JOB-02, JOB-03, JOB-04
**Success Criteria** (what must be TRUE):
  1. Classification job fires every 2 minutes and processes any unclassified raw_messages without manual intervention
  2. Matching job fires every 5 minutes and writes delivery_queue entries for any unmatched new vacancies
  3. Instant-mode dispatcher fires every 30 seconds and drains delivery_queue; digest dispatcher fires on configured cron and delivers batches
  4. The system survives a full `docker-compose down && docker-compose up` cycle with all jobs resuming correctly and no data loss
**Quality Gates**:
  - Integration test: full pipeline run from raw message → delivery_queue entry completes within one scheduler cycle
  - Restart resilience test: `docker-compose down && docker-compose up` with seeded data; assert no messages are re-delivered or lost
  - All APScheduler job errors surface as structured log entries (no silent failures)
**Exit Artifacts**:
  - APScheduler integration wiring all jobs (classification, matching, instant dispatch, digest dispatch)
  - Full restart resilience verification
  - Metrics / observability summary (job durations, error rates visible in logs)
**Plans**: 3 plans
Plans:
- [ ] 06-01-PLAN.md — Backend APScheduler migration: shared scheduler helpers, polling/classification/matching jobs, FastAPI lifespan wiring
- [ ] 06-02-PLAN.md — Bot APScheduler migration: instant interval job, digest cron job, bot lifecycle shutdown
- [ ] 06-03-PLAN.md — Production hardening: scheduler integration tests, restart resilience tests, operational UAT

### Phase 7: Matching Correctness & Cleanup
**Goal**: Vacancy status transitions correctly after matching (new→active), dead digest code is consolidated, and all REQUIREMENTS.md tracking lags are resolved
**Depends on**: Phase 6
**Requirements**: MAT-01, VAC-01
**Gap Closure**: Closes gaps from v1.0 milestone audit
**Success Criteria** (what must be TRUE):
  1. After the matching job processes a vacancy, its status transitions from `new` to `active`; vacancies no longer accumulate unbounded in the `new` pool
  2. `bot/delivery/digest.py` dead `_run_digest_cycle` is removed; digest logic lives exclusively in `bot/delivery/loop.py`
  3. All REQUIREMENTS.md checkboxes reflect actual implementation state (CLS-02, CLS-03, SUB-03, MAT-02, MAT-03, JOB-01–04 marked complete)
**Plans**: 1 plan
Plans:
- [ ] 07-01-PLAN.md — Vacancy status transition (new→active) in matching job + test coverage + REQUIREMENTS.md cleanup

## Progress

**Execution Order:**
Phases execute in numeric order: 0 → 1 → 2 → 3 → 4 → 5 → 6 → 7

| Phase | Plans Complete | Status | Completed |
|-------|----------------|--------|-----------|
| 0. Foundations | 3/3 | Complete | 2026-04-27 |
| 1. Schema & Ingestion | 4/4 | Complete   | 2026-04-29 |
| 2. Classification Pipeline | 4/4 | Complete | 2026-04-29 |
| 3. Subscriptions & Matching | 4/4 | Complete | 2026-04-30 |
| 4. Bot UX & Delivery API | 3/3 | Complete | 2026-04-30 |
| 5. Dispatcher Reliability | 3/3 | Complete | 2026-05-01 |
| 6. Scheduler & Hardening | 3/3 | Complete | 2026-05-01 |
| 7. Matching Correctness & Cleanup | 1/1 | Complete   | 2026-05-01 |
