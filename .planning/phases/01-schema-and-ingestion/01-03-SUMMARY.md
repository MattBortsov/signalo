---
phase: 01-schema-and-ingestion
plan: 03
subsystem: ingestion
tags: [telethon, mtproto, telegram, structlog, asyncio, sqlalchemy, tdd]

requires:
  - phase: 01-schema-and-ingestion plan 01
    provides: Source + RawMessage SQLAlchemy models, shared/config.py with
      telegram_api_id/hash/session_string/flood_sleep_threshold settings

provides:
  - TelethonClientFactory (build_telethon_client async context manager)
  - poll_source(source, client, db, backfill_limit) coroutine
  - JobRunResult dataclass with all per-cycle log fields
  - ING-01/02/03/04 closed at the primitive level

affects: [01-04-continuous-loop, 01-05-sources-api]

tech-stack:
  added: [telethon==1.36.0]
  patterns:
    - async context manager for Telethon lifecycle (connect/disconnect)
    - TDD red-green for both factory and poller modules
    - Application-layer dedup + DB-layer IntegrityError fallback
    - access_hash cached on Source row to prevent hot-path resolution
    - structlog structured events per-cycle (poller.cycle, poller.flood_wait,
      poller.error)

key-files:
  created:
    - backend/ingestion/__init__.py
    - backend/ingestion/telethon_client.py
    - backend/ingestion/poller.py
    - tests/test_poller_unit.py
  modified:
    - backend/requirements.txt

key-decisions:
  - "flood_sleep_threshold=0 on TelegramClient forces every FloodWait to
    surface as exception; poller propagates backoff via source.flood_wait_until
    instead of asyncio.sleep (Pitfall 1 guard)"
  - "Dedup at both app layer (SELECT before INSERT) and DB layer
    (IntegrityError catch): app layer gives clean duplicates_skipped counter;
    DB constraint catches races from concurrent polls"
  - "access_hash cached on Source after first get_entity(); skipped on all
    subsequent polls unless both channel_id and access_hash are None"
  - "poll_source never raises: FloodWaitError and general Exception both
    caught and returned as result.error / result.flood_wait_seconds"
  - "reverse=True on iter_messages: oldest-first iteration keeps
    last_message_id monotonic even on crash mid-fetch"

patterns-established:
  - "poller.cycle log: emit after every poll with job_run_id, source_id,
    channel_id, messages_fetched, duplicates_skipped, retry_count"
  - "poller.flood_wait log: emit with wait_seconds + exc_info=True when
    FloodWaitError is caught"
  - "poller.error log: emit with exc_info=True on unexpected Exception"
  - "JobRunResult.to_dict() serializes to plain dict for API response reuse
    in Plan 04 backfill endpoint"

requirements-completed: [ING-01, ING-02, ING-03, ING-04]

duration: 4min
completed: 2026-04-29
---

# Phase 01 Plan 03: Telethon Ingestion Core Summary

**Telethon MTProto ingestion primitive: TelethonClientFactory with flood_sleep_threshold=0 and poll_source coroutine implementing dedup, access_hash caching, FloodWait backoff, and per-cycle structured logging**

## Performance

- **Duration:** 4 min
- **Started:** 2026-04-29T08:04:07Z
- **Completed:** 2026-04-29T08:08:36Z
- **Tasks:** 2
- **Files modified:** 5

## Accomplishments

- `build_telethon_client()` async context manager wraps TelegramClient with
  `flood_sleep_threshold=0`, validates credentials/session on construction,
  calls `get_me()` to verify auth, disconnects on exit even on error
- `poll_source()` coroutine fetches new messages via `iter_messages(reverse=True,
  min_id=last_message_id)`, deduplicates at app + DB layers, persists RawMessage
  rows, advances `source.last_message_id` and `source.last_checked_at`, and
  always returns a `JobRunResult` without raising
- ING-01 through ING-04 all closed at primitive level; Plan 04 wires the
  continuous loop and manual backfill endpoint on top of this primitive
- 14 unit tests passing with fully mocked Telethon (no live Telegram or DB)

## Task Commits

Each task was committed atomically:

1. **Task 1 RED: TelethonClientFactory tests** - `78b30ce` (test)
2. **Task 1 GREEN: TelethonClientFactory implementation** - `ddaf48a` (feat)
3. **Task 2 RED: poll_source tests** - `8e1970e` (test)
4. **Task 2 GREEN: poll_source implementation** - `9478244` (feat)

_Note: TDD tasks have two commits each (test RED then implementation GREEN)_

## Files Created/Modified

- `backend/ingestion/__init__.py` - Package marker
- `backend/ingestion/telethon_client.py` - TelethonClientFactory with
  `_build_client()` and `build_telethon_client()` async context manager
- `backend/ingestion/poller.py` - `JobRunResult` dataclass and
  `poll_source(source, client, db, backfill_limit)` coroutine
- `backend/requirements.txt` - Added `telethon==1.36.0`
- `tests/test_poller_unit.py` - 14 unit tests (5 factory + 9 poller)

## Decisions Made

- `flood_sleep_threshold=0` enforced via `settings.flood_sleep_threshold`
  (default 0): every FloodWait surfaces as exception for explicit backoff
  handling rather than silent SDK sleep
- Dedup strategy uses both layers: `SELECT` before `INSERT` (clean counter)
  plus `IntegrityError` catch (race-condition safety)
- `access_hash` cached on `Source` row after first `get_entity()` call;
  hot path skips resolution entirely when both `channel_id` and `access_hash`
  are non-None
- `poll_source` never re-raises: both `FloodWaitError` and general `Exception`
  are caught, logged, and returned in `JobRunResult` fields

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Patching strategy for async tests using StringSession**
- **Found during:** Task 1 GREEN (test verification)
- **Issue:** Tests patched `TelegramClient` but `StringSession("1Aaaaa")` was
  called before the mock was active, causing `binascii.Error` on invalid base64
- **Fix:** Async context manager tests switched to patching `_build_client`
  directly (returns mock client); the `flood_sleep_threshold` test patches
  both `TelegramClient` and `StringSession`
- **Files modified:** `tests/test_poller_unit.py`
- **Verification:** All 5 factory tests pass GREEN
- **Committed in:** `ddaf48a` (Task 1 feat commit)

---

**Total deviations:** 1 auto-fixed (Rule 1 — bug in test mock strategy)
**Impact on plan:** Fix was necessary for test correctness; no production code
changed. No scope creep.

## Issues Encountered

- Telethon venv was not pre-installed; installed `telethon==1.36.0` (plus
  transitive deps `pyaes`, `pyasn1`, `rsa`) into `.venv` via pip during Task 1

## Open Items for Plan 04

- Plan 04 must add an integration test that exercises `poll_source` against
  the real test DB to verify the `UniqueConstraint` catches racing inserts
- Plan 04 wires `poll_source` into the continuous interval loop
  (FastAPI lifespan + APScheduler) and exposes the manual backfill endpoint
  (SRC-03) that returns `JobRunResult` as the API response payload

## Next Phase Readiness

- Ingestion primitive complete: Plan 04 can import `poll_source` and
  `build_telethon_client` immediately
- `JobRunResult.to_dict()` contract stable; Plan 04 backfill endpoint uses it
  as response payload without modification

---
*Phase: 01-schema-and-ingestion*
*Completed: 2026-04-29*
