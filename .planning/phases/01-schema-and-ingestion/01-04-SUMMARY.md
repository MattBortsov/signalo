---
phase: 01-schema-and-ingestion
plan: "04"
subsystem: ingestion
tags: [fastapi, asyncio, telethon, sqlalchemy, asyncpg, pytest, polling, scheduler]

# Dependency graph
requires:
  - phase: 01-schema-and-ingestion
    provides: poll_source() primitive (Plan 03), sources CRUD router (Plan 02), async DB engine (Plan 01)
provides:
  - "Continuous polling loop (run_polling_loop) wired into FastAPI lifespan via asyncio.create_task"
  - "Manual backfill endpoint POST /api/sources/{id}/backfill (SRC-03)"
  - "Phase 1 quality gate: idempotency verified via live-DB integration test"
  - "FloodWait recovery without crash verified via live-DB integration test"
affects: [02-classification, 03-matching, integration-tests, observability]

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "Per-cycle Telethon connection (open/close each cycle) — simpler cancellation, acceptable at low volume"
    - "Per-source fresh AsyncSession in polling loop — isolates hung queries per Pitfall 1"
    - "INTER_SOURCE_DELAY_SEC=2 stagger between source polls — avoids Telegram flood cascades"
    - "NullPool in test conftest — prevents asyncpg cross-event-loop contamination across pytest function-scoped tests"
    - "asyncio.create_task (Anti-Pattern 1 guard) — never asyncio.run() inside FastAPI lifespan"

key-files:
  created:
    - backend/ingestion/scheduler.py
    - tests/test_poller_integration.py
    - tests/test_backfill_endpoint.py
  modified:
    - backend/main.py
    - backend/routers/sources.py
    - backend/schemas/sources.py
    - pytest.ini
    - tests/conftest.py

key-decisions:
  - "Per-cycle Telethon connection accepted for v1 — open/close each cycle; revisit if low-volume polling proves wasteful"
  - "NullPool in test engine: module-level asyncpg engine singleton causes cross-loop errors when pytest-asyncio 0.24.0 creates per-test loops; NullPool disables pooling so connections don't outlive their loop"
  - "asyncio_default_fixture_loop_scope (not asyncio_default_test_loop_scope) is the correct pytest.ini key for pytest-asyncio 0.24.0"
  - "start_polling_task returns None when credentials missing — FastAPI still starts in dev without TELEGRAM_SESSION_STRING"

patterns-established:
  - "Lifespan pattern: migrations first, then asyncio.create_task(loop), yield, finally cancel+await task"
  - "Test pattern: NullPool engine in conftest for cross-test asyncpg safety"
  - "Endpoint pattern: build_telethon_client context manager + poll_source + return JobRunResult envelope"

requirements-completed: [SRC-03, ING-01, ING-02, ING-03, ING-04]

# Metrics
duration: 7min
completed: 2026-04-29
---

# Phase 01 Plan 04: Polling Scheduler + Backfill Endpoint Summary

**Continuous background polling loop wired into FastAPI lifespan via asyncio.create_task, with per-source NullPool-safe sessions, flood-wait skip logic, and POST /api/sources/{id}/backfill endpoint (SRC-03)**

## Performance

- **Duration:** 7 min
- **Started:** 2026-04-29T12:40:42Z
- **Completed:** 2026-04-29T12:47:57Z
- **Tasks:** 2
- **Files modified:** 8

## Accomplishments

- Built `backend/ingestion/scheduler.py` with `run_polling_loop()`, `_run_one_cycle()`, `_list_pollable_source_ids()`, and `start_polling_task(app)` — polls all active, non-flood-waited sources per cycle with INTER_SOURCE_DELAY_SEC=2 stagger
- Wired polling task into FastAPI lifespan: starts after alembic migrations, cancels/awaits in `finally` after `yield`; missing Telethon credentials log `poller.disabled` and FastAPI still starts
- Added `POST /api/sources/{id}/backfill` (SRC-03) guarded by `Depends(require_admin)`, returning `JobRunResult` envelope
- Closed Phase 1 quality gate (idempotency) and success criterion #5 (FloodWait recovery) via live-DB integration tests
- Fixed cross-test asyncpg event-loop contamination with NullPool engine in conftest

## Task Commits

Each task was committed atomically:

1. **Task 1: Build run_polling_loop scheduler + lifespan integration** - `0b2407a` (feat)
2. **Task 2: Add manual backfill endpoint SRC-03 + live-DB integration tests** - `8e25811` (feat)

## Files Created/Modified

- `backend/ingestion/scheduler.py` — `run_polling_loop()`, `_run_one_cycle()`, `_list_pollable_source_ids()`, `start_polling_task(app)` with asyncio.create_task and flood_wait_until filter
- `backend/main.py` — lifespan extended with polling task start/cancel
- `backend/routers/sources.py` — added `POST /{source_id}/backfill` endpoint
- `backend/schemas/sources.py` — added `BackfillRequest(limit: int | None, ge=1, le=1000)`
- `tests/test_poller_integration.py` — scheduler unit tests + live-DB integration tests (idempotency, last_message_id advancement, FloodWait persistence)
- `tests/test_backfill_endpoint.py` — 4 contract tests for backfill endpoint
- `pytest.ini` — corrected `asyncio_default_fixture_loop_scope` (was unrecognized `asyncio_default_test_loop_scope`)
- `tests/conftest.py` — patched `shared.database` engine with `NullPool` to prevent cross-test loop contamination

## Decisions Made

- **Per-cycle Telethon connection:** open/close the Telethon client on each poll cycle rather than keeping it alive for the loop's lifetime. Simpler cancellation, resilient to connection drops, acceptable at Phase 1 channel volumes.
- **NullPool in tests:** the module-level `shared.database.engine` singleton binds asyncpg connections to the event loop that first created it. With pytest-asyncio 0.24.0 using function-scoped loops by default, each test after the first would fail with "Task got Future attached to a different loop". `NullPool` disables connection reuse so there is no loop-bound pool to conflict across tests.
- **`asyncio_default_fixture_loop_scope` (not `asyncio_default_test_loop_scope`):** the key in `pytest.ini` was wrong for pytest-asyncio 0.24.0; the old name was silently ignored (logged as `PytestConfigWarning: Unknown config option`), making the session-loop intent a no-op.
- **`start_polling_task` returns None for missing credentials:** dev environments without `TELEGRAM_SESSION_STRING` still get a working FastAPI /health endpoint; only the poller is disabled.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Fixed pytest.ini asyncio_default_fixture_loop_scope typo**
- **Found during:** Task 2 (backfill endpoint tests)
- **Issue:** `pytest.ini` had `asyncio_default_test_loop_scope = session` which is not a recognized config key for pytest-asyncio 0.24.0 — silently ignored, causing each async test to create its own event loop
- **Fix:** Changed to `asyncio_default_fixture_loop_scope = session` (the correct key)
- **Files modified:** `pytest.ini`
- **Verification:** All 71 tests pass in sequence
- **Committed in:** `8e25811` (Task 2 commit)

**2. [Rule 1 - Bug] Patched shared.database engine with NullPool in conftest**
- **Found during:** Task 2 (backfill endpoint tests failing when run after other tests)
- **Issue:** Module-level `create_async_engine` in `shared/database.py` creates asyncpg connections bound to the first test's event loop. Subsequent tests (different function-scoped loops) hit "Task got Future attached to a different loop"
- **Fix:** In `conftest.py`, replaced the module-level engine and session factory with `NullPool` variants after env defaults are set, before any test runs
- **Files modified:** `tests/conftest.py`
- **Verification:** `pytest tests/test_sources_api.py tests/test_backfill_endpoint.py tests/test_poller_integration.py` — 71 passed
- **Committed in:** `8e25811` (Task 2 commit)

---

**Total deviations:** 2 auto-fixed (2 bugs)
**Impact on plan:** Both fixes necessary for correct multi-test-file execution. The first was a config key typo present since Plan 02; the second is the canonical asyncpg+pytest-asyncio cross-loop fix. No scope creep.

## Issues Encountered

The `_ensure_schema` autouse fixture in `test_backfill_endpoint.py` uses `asyncio.to_thread` — this is fine because alembic runs in a thread executor that completes before any async DB calls. The loop contamination was entirely in the connection pool (not in the migration thread), addressed by NullPool.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Phase 1 is fully closed: SRC-01/02/03/04 + ING-01/02/03/04 + INF-03 all satisfied
- The polling loop starts automatically when `TELEGRAM_SESSION_STRING` is set in the environment
- Phase 2 (classification) can import `RawMessage` rows created by the Phase 1 poller and call `poll_source` for backfill
- No blockers for Phase 2

---
*Phase: 01-schema-and-ingestion*
*Completed: 2026-04-29*
