---
gsd_state_version: 1.0
milestone: v1.0
milestone_name: milestone
status: active
stopped_at: Full pytest suite clean after scheduler/restart/retry fixes
last_updated: "2026-05-01T15:11:04.000Z"
progress:
  total_phases: 8
  completed_phases: 8
  total_plans: 24
  completed_plans: 25
---

# Project State

## Project Reference

See: .planning/PROJECT.md (updated 2026-04-27)

**Core value:** Users receive only the vacancies that match their personal filters — no noise, no duplicates, never the same posting twice.
**Current focus:** Phase 07 — matching-correctness

## Current Position

Phase: 07 (matching-correctness) — COMPLETE
Plan: 1 of 1

## Performance Metrics

**Velocity:**

- Total plans completed: 0
- Average duration: —
- Total execution time: —

**By Phase:**

| Phase | Plans | Total | Avg/Plan |
|-------|-------|-------|----------|
| - | - | - | - |

**Recent Trend:**

- Last 5 plans: —
- Trend: —

*Updated after each plan completion*
| Phase 00-foundations P02 | 14min | 3 tasks | 7 files |
| Phase 00-foundations P03 | prior session | 3 tasks | 5 files |
| Phase 01-schema-and-ingestion P01 | 6 | 3 tasks | 5 files |
| Phase 01-schema-and-ingestion P02 | 8 | 2 tasks | 8 files |
| Phase 01-schema-and-ingestion P03 | 4 | 2 tasks | 5 files |
| Phase 01 P04 | 7 | 2 tasks | 8 files |
| Phase 02-classification-pipeline P01 | 12 | 3 tasks | 6 files |
| Phase 02-classification-pipeline P02 | 6 | 2 tasks | 3 files |
| Phase 03 P01 | 8 | 3 tasks | 5 files |
| Phase 05 P01 | 900s | 2 tasks | 8 files |
| Phase 05-dispatcher-reliability P02 | 15 | 2 tasks | 4 files |
| Phase 07 P01 | 361 | 3 tasks | 4 files |

## Accumulated Context

### Decisions

Decisions are logged in PROJECT.md Key Decisions table.
Recent decisions affecting current work:

- All phases: Single-process async — FastAPI lifespan starts `asyncio.create_task(dp.start_polling(...))`, never `asyncio.run()`
- Phase 0: Docker Compose dev/prod profiles; all services require healthchecks before dependents start; test DB runs as a separate Compose profile
- Phase 0: JSON structured logging with correlation IDs from day one; error traces routed to Telegram operator chat or stderr in dev
- Phase 1: Use `google-genai 1.73.1` (not deprecated `google-generativeai`); Redis:7-alpine in Docker Compose for both FSM state and token-bucket throttle
- Phase 1: Every poll cycle emits job_run_id, channel_id, messages_fetched, duplicates_skipped, retry_count; FloodWait events logged with wait_seconds
- Phase 2: Gemini Flash Lite gated behind rule-based prefilter (target ≥75% rejection); calibrate confidence thresholds against 50+ real messages before hardcoding
- Phase 3: Salary filter only fires when vacancy salary is specified and in matching currency — do not reject vacancies with missing salary
- Phase 4: `RedisStorage` for aiogram FSM from day one; `MemoryStorage` loses state on restart
- Phase 5: Token-bucket throttle cap at 25 msg/sec; 429 retry uses Telegram-supplied retry_after; digest mode idempotency enforced at delivery_log level
- [Phase 00-foundations]: alembic.ini has placeholder URL; env.py overrides via settings.database_url at runtime — no real credentials in tracked files
- [Phase 00-foundations]: Bot healthcheck disabled (disable: true) — no HTTP server in polling bot; minimal approach for Phase 0
- [Phase 00-foundations]: docker-compose.yml name: tgmonitor explicit to handle Cyrillic working directory path causing empty project name
- [Phase 00-foundations]: CorrelationIDMiddleware catches exceptions directly — Starlette BaseHTTPMiddleware swallows exceptions before FastAPI handlers; fix ensures 500 envelope always returned
- [Phase 00-foundations]: Phase 0 source_channels table is deliberately minimal (8 columns); Phase 1 adds richer tables rather than expanding source_channels
- [Phase 00-foundations]: Alembic chain root: revision 0001_source_channels has down_revision=None; Phase 1 migration must set down_revision='0001_source_channels'
- [Phase 00-foundations]: manage.py seed uses SELECT-before-INSERT for human-readable idempotency messaging; new admin subcommands use same argparse subparser pattern
- [Phase 01-schema-and-ingestion]: session_string stored plaintext TEXT on sources for v1; encryption deferred per PITFALLS.md Recovery Strategies
- [Phase 01-schema-and-ingestion]: Source separate from SourceChannel; two unique constraints (username + channel_id) prevent double-add; flood_sleep_threshold=0 surfaces FloodWait to caller
- [Phase 01-schema-and-ingestion]: Migration chain: Phase 2+ migrations must set down_revision = '0002_sources_raw_messages'
- [Phase 01-schema-and-ingestion]: flood_sleep_threshold=0 on TelegramClient forces FloodWait to surface as exception; poller propagates backoff via source.flood_wait_until (Pitfall 1 guard)
- [Phase 01-schema-and-ingestion]: Dedup at both app layer (SELECT before INSERT for clean counter) and DB layer (IntegrityError catch for race safety)
- [Phase 01-schema-and-ingestion]: access_hash cached on Source after first get_entity(); hot path skips resolution when both channel_id and access_hash are non-None
- [Phase 01-schema-and-ingestion]: poll_source never raises: FloodWaitError and general Exception both caught; results returned in JobRunResult fields
- [Phase 01-schema-and-ingestion]: X-Admin-Id header for admin auth in Phase 1 — intentional placeholder; Phase 4 replaces with Telegram bot identity from aiogram context
- [Phase 01-schema-and-ingestion]: asyncio_default_test_loop_scope=session in pytest.ini prevents asyncpg 'different event loop' errors across DB integration tests
- [Phase 01]: Per-cycle Telethon connection (open/close each cycle) accepted for v1 — simpler cancellation; revisit if low-volume polling proves wasteful
- [Phase 01]: NullPool in test engine: asyncpg connections bind to the event loop that first uses them; NullPool disables pooling so each test's function-scoped loop gets fresh connections
- [Phase 01]: asyncio_default_fixture_loop_scope (not asyncio_default_test_loop_scope) is correct for pytest-asyncio 0.24.0; wrong key was silently ignored causing cross-test loop errors
- [Phase 02-classification-pipeline]: Alembic VARCHAR(32) version_num column too short for descriptive revision IDs; patched env.py version_table_impl to use VARCHAR(64)
- [Phase 02-classification-pipeline]: SAEnum create_type=False on ORM models prevents duplicate PG type creation; migration handles explicit type creation with checkfirst=True
- [Phase 02-classification-pipeline]: JOB_KEYWORDS and JOB_REGEXES exported as module-level tuples for test access and future calibration
- [Phase 02-classification-pipeline]: classify_message never raises — all exception paths wrapped in ClassificationJobResult.error so batch loop always continues
- [Phase 02-classification-pipeline]: IntegrityError on vacancy insert treated as race: rollback + re-fetch fingerprint = duplicate_skipped (not error)
- [Phase 02-classification-pipeline]: start_classification_task returns None when GEMINI_API_KEY empty — logs classifier.disabled instead of spinning with errors
- [Phase 03]: ARRAY(Text) columns on Subscription for multi-value filter fields (include_keywords, exclude_keywords, skills, locations, work_formats, seniority_levels)
- [Phase 03]: uq_subscriptions_user_id enforces one-subscription-per-user; uq_delivery_log_user_vacancy prevents duplicate deliveries at DB level
- [Phase 05]: Token-bucket uses _tokens/_last_refill refill (not sliding window) for sub-second precision; acquire() in _send_one not cycle loop
- [Phase 06]: Backend and bot background jobs run through APScheduler MemoryJobStore; legacy loop wrappers remain for direct-call compatibility
- [Phase 07]: vacancy.status flips new->active unconditionally after processing to bound the new pool
- [Phase 07]: digest.py reduced to parse_digest_schedule only; live dispatch canonical in loop.py

### Pending Todos

None yet.

### Blockers/Concerns

- Gemini Flash Lite confidence threshold values — empirical calibration needed in Phase 2 before Phase 3 matching
- aiogram 3.27.0 + FastAPI co-process shutdown sequence — verify exact teardown order during Phase 4 spike
- Salary currency handling (RUB vs USD) — decide normalization approach before Phase 3 matching implementation

## Session Continuity

Last session: 2026-05-01T15:11:04.000Z
Stopped at: Full pytest suite clean — 220 passed
Resume file: None
