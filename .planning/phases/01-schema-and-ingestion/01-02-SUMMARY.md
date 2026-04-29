---
phase: 01-schema-and-ingestion
plan: "02"
subsystem: api
tags: [fastapi, sqlalchemy, pydantic, httpx, asyncpg, admin-auth]

requires:
  - phase: 01-schema-and-ingestion/01-01
    provides: Source + RawMessage ORM models, Alembic migration 0002_sources_raw_messages

provides:
  - /api/sources POST/GET/PATCH/DELETE endpoints, admin-guarded via X-Admin-Id header
  - backend/deps.py with get_db (async session) and require_admin (header-based guard)
  - backend/schemas/sources.py with SourceCreate, SourceUpdate, SourceOut Pydantic v2 models
  - backend/routers/sources.py with full CRUD handler set using SQLAlchemy async sessions
  - 16 tests covering auth logic, schema validation, and CRUD integration against test DB

affects:
  - 01-schema-and-ingestion/01-03 (poller reads from sources table; depends on is_active flag)
  - 01-schema-and-ingestion/01-04 (backfill endpoint builds on same router/deps pattern)
  - 04-bot-and-delivery (Phase 4 replaces X-Admin-Id with real Telegram identity)

tech-stack:
  added: []
  patterns:
    - Handlers raise HTTPException; existing http_exception_handler in main.py wraps to {data:null,error:detail}
    - _envelope(data) helper returns {data: ..., error: null} on success
    - IntegrityError caught post-commit to detect duplicate username → 409
    - X-Admin-Id header as Phase 1 admin auth placeholder (documented for Phase 4 replacement)
    - session-scoped asyncio event loop for pytest to avoid asyncpg 'different loop' failures

key-files:
  created:
    - backend/deps.py
    - backend/schemas/__init__.py
    - backend/schemas/sources.py
    - backend/routers/__init__.py
    - backend/routers/sources.py
    - tests/test_sources_api.py
  modified:
    - backend/main.py
    - pytest.ini

key-decisions:
  - "X-Admin-Id header for admin auth in Phase 1 — intentionally minimal placeholder; Phase 4 replaces with Telegram bot identity"
  - "Handlers raise HTTPException rather than returning error JSON manually — existing exception handler in main.py produces the envelope"
  - "pytest.ini asyncio_default_test_loop_scope=session to prevent asyncpg 'different event loop' errors across DB tests"
  - "IntegrityError rollback pattern for duplicate username detection — avoids SELECT-before-INSERT race condition"

patterns-established:
  - "Router pattern: APIRouter(prefix='/api/...', tags=['...']) registered via app.include_router in main.py"
  - "Auth dependency: Depends(require_admin) on every endpoint — missing header=401, invalid=401, not in list=403"
  - "Test DB skip pattern: _testdb_reachable() socket probe + pytestmark_db skipif marker"
  - "Envelope helper: _envelope(data) returns {data: ..., error: None} — errors go through HTTPException"

requirements-completed: [SRC-01, SRC-02, SRC-04]

duration: 8min
completed: "2026-04-29"
---

# Phase 01 Plan 02: Schema and Ingestion - Sources CRUD API Summary

**Admin-facing /api/sources REST API with POST/GET/PATCH/DELETE handlers, X-Admin-Id header guard, SQLAlchemy async sessions, and 16 tests covering auth, CRUD, and duplicate detection**

## Performance

- **Duration:** ~8 min
- **Started:** 2026-04-29T08:04:05Z
- **Completed:** 2026-04-29T08:12:47Z
- **Tasks:** 2 (both TDD)
- **Files modified:** 8

## Accomplishments
- Built admin-facing CRUD API for managing Telegram source channels (closes SRC-01, SRC-02, SRC-04)
- Established deps.py pattern with get_db + require_admin used by all subsequent routers
- All 16 tests pass: 7 unit tests (auth logic + schema validation + router metadata) and 9 integration tests (full CRUD against live test DB)
- Wired router into main.py after middleware, before route definitions

## Task Commits

Each task was committed atomically:

1. **Task 1: Build deps + Pydantic schemas + router skeleton** — committed within `ddaf48a` (included in prior 01-03 session bootstrap)
2. **Task 2: Implement CRUD handlers + wire router into FastAPI app** — `2d64685` (feat)

_Note: Task 1 files (deps.py, schemas/, routers/) were committed as part of the 01-03 bootstrap in the prior session. This plan execution completed Task 2 (wiring + test infrastructure fix)._

## Files Created/Modified
- `backend/deps.py` — get_db async session generator and require_admin X-Admin-Id header dependency
- `backend/schemas/sources.py` — SourceCreate (username required, title optional), SourceUpdate (is_active + title), SourceOut (all metadata fields, from_attributes=True)
- `backend/routers/sources.py` — POST/GET/PATCH/DELETE with _envelope helper, IntegrityError duplicate handling, structlog entries
- `backend/routers/__init__.py` — package init
- `backend/schemas/__init__.py` — package init
- `backend/main.py` — added app.include_router(sources_router_mod.router) after middleware
- `tests/test_sources_api.py` — 7 unit + 9 integration tests with _testdb_reachable skip pattern
- `pytest.ini` — added asyncio_default_test_loop_scope=session

## Decisions Made
- **X-Admin-Id header auth**: Intentionally minimal for Phase 1. The bot (Phase 4) will replace this with real Telegram user identity from aiogram context. Documented in require_admin docstring.
- **HTTPException pattern**: Handlers raise HTTPException; the existing http_exception_handler in main.py produces the {data: null, error: detail} envelope. No error JSON returned manually from handlers.
- **Session-scoped event loop**: Added asyncio_default_test_loop_scope=session to pytest.ini. Without this, asyncpg connections created at engine-init time fail when pytest-asyncio creates a new event loop per test (RuntimeError: Task got Future attached to a different loop).
- **IntegrityError on commit**: The duplicate username detection catches IntegrityError after commit (not SELECT-before-INSERT) to avoid race conditions and leverage the database's unique constraint as the authoritative guard.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing Critical] Added asyncio_default_test_loop_scope=session to pytest.ini**
- **Found during:** Task 2 (integration tests running against test DB)
- **Issue:** pytest-asyncio creates a new event loop per test function by default; asyncpg connection pool initialized at module load time gets bound to the first test's event loop, causing RuntimeError on subsequent tests
- **Fix:** Added `asyncio_default_test_loop_scope = session` to `pytest.ini` so all tests share a single event loop, matching the connection pool's lifetime
- **Files modified:** `pytest.ini`
- **Verification:** All 16 tests pass when run together; previously 6 integration tests failed
- **Committed in:** `2d64685` (Task 2 commit)

---

**Total deviations:** 1 auto-fixed (Rule 2 — missing critical test infrastructure)
**Impact on plan:** Essential for test suite correctness. No scope creep. Fix applies to all future async DB tests in this project.

## Issues Encountered
- The temp test venv didn't have `telethon` installed, so `tests/test_poller_unit.py` (from Plan 01-03) showed 14 failures. These are pre-existing and out-of-scope for this plan — not caused by 01-02 changes.

## User Setup Required
None — no external service configuration required. Test DB must be running (`docker compose --profile test up -d db_test`) for integration tests; they skip cleanly when unreachable.

## Next Phase Readiness
- Sources CRUD API fully operational; poller (01-03) can now query `SELECT ... WHERE is_active=true` and trust source metadata
- Backfill endpoint (01-04) can import `require_admin`, `get_db`, `SourceOut` directly from this plan's modules
- SRC-03 (manual backfill) intentionally deferred to Plan 04 where the poller exists and backfill can call into it

---
*Phase: 01-schema-and-ingestion*
*Completed: 2026-04-29*
