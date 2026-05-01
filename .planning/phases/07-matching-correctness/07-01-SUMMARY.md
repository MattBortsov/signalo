---
phase: 07-matching-correctness
plan: "01"
subsystem: matching, delivery, requirements
tags: [matching, vacancy-status, dead-code, requirements]
dependency_graph:
  requires: []
  provides: [bounded-new-vacancy-pool, consolidated-digest-code, completed-MAT-01-VAC-01]
  affects: [backend/matching/job.py, bot/delivery/digest.py]
tech_stack:
  added: []
  patterns: [tdd-red-green, status-state-machine]
key_files:
  created: []
  modified:
    - backend/matching/job.py
    - tests/test_matching_job.py
    - bot/delivery/digest.py
    - bot/delivery/formatter.py
    - tests/test_card_formatter.py
    - backend/alembic/versions/0006_dispatcher_reliability.py
    - .planning/REQUIREMENTS.md
decisions:
  - "vacancy.status flips new->active unconditionally after processing (not only on match) — ensures unmatched vacancies don't accumulate in new pool forever"
  - "digest.py reduced to parse_digest_schedule only — live dispatch canonical in loop.py"
metrics:
  duration_sec: 361
  completed_date: "2026-05-01"
  tasks_completed: 3
  files_modified: 7
---

# Phase 7 Plan 1: Matching Correctness & Dead-Code Cleanup Summary

**One-liner:** Vacancy status transitions new->active after every matching cycle pass; duplicate digest implementation removed from digest.py; MAT-01 and VAC-01 marked complete.

## Tasks Completed

| Task | Name | Commit | Files |
|------|------|--------|-------|
| 1 | Vacancy status new->active in matching cycle (TDD) | 6074fb6 | backend/matching/job.py, tests/test_matching_job.py |
| 2 | Remove dead digest implementation | 19bd195 | bot/delivery/digest.py |
| 3 | Update REQUIREMENTS.md for MAT-01 and VAC-01 | 68d15f2 | .planning/REQUIREMENTS.md |

## Diff Summary

### backend/matching/job.py

- Added `vacancies_activated: int = 0` field to `MatchingCycleResult`
- Added `vacancy.status = VacancyStatus.active` + `result.vacancies_activated += 1` after the inner subscription loop (inside the vacancy for-loop), before `db.commit()`
- Added `vacancies_activated` to the `matching.cycle_summary` log call
- Every processed vacancy now transitions from `new` to `active` regardless of whether it matched any subscription

### tests/test_matching_job.py

- Added `VacancyStatus` to imports
- Added `status` parameter to `_seed_vacancy` helper (default `VacancyStatus.new`)
- Added 3 new tests:
  - `test_matching_transitions_vacancy_status_to_active` — seeded vacancy matches, status flips
  - `test_matching_transitions_status_even_when_no_subscriptions_match` — no match, status still flips
  - `test_matching_does_not_reprocess_active_vacancies` — only new vacancies are processed
- All 10 matching tests pass

### bot/delivery/digest.py

Reduced from 148 lines to 20 lines. Deleted symbols:
- `PENDING_STATUS`, `SENT_STATUS`
- `_is_digest_due`, `_already_delivered`, `_fetch_digest_users`, `_fetch_pending_for_user`
- `_build_digest_text`, `_process_user_digest`, `_run_digest_cycle`, `run_digest_loop`

Retained: module docstring, `from __future__ import annotations`, `from datetime import datetime`, `MAX_DIGEST_SLOTS_PER_DAY`, `MIN_DIGEST_SLOTS_PER_DAY`, `parse_digest_schedule`.

`tests/test_digest_loop.py` was already importing from `bot.delivery.loop` — no migration needed.

### .planning/REQUIREMENTS.md

- `MAT-01` checkbox changed from `[ ]` to `[x]`
- `VAC-01` was already `[x]`
- Traceability table: VAC-01 and MAT-01 changed from `Pending` to `Complete`
- Added Phase 7 footer note

### Post-completion verification fixes

- Restored `format_digest_line` in `bot/delivery/formatter.py`; `bot/delivery/loop.py` depends on it for live digest dispatch.
- Added focused formatter tests for compact digest line output and fallback values.
- Fixed `0006_dispatcher_reliability.down_revision` from stale `0005_opp_cats_prefs` to actual `0005_opportunity_categories_preferences`, restoring Alembic revision traversal.

## Test Counts

- Before: 7 matching tests, 6 digest tests, 10 delivery loop tests
- After: 10 matching tests (+3 new), 6 digest tests (unchanged), 10 delivery loop tests
- Phase 7 targeted verification: `tests/test_matching_job.py tests/test_digest_loop.py` — 15 passed
- Formatter verification: `tests/test_card_formatter.py` — 9 passed
- Full suite after scheduler/restart/retry cleanup: 220 passed.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocker] Test DB alembic version mismatch**
- **Found during:** Task 1 (TDD RED phase)
- **Issue:** `alembic_version` table in test DB had `version_num` stored as `0003_vacancies_classification_status` but the migration file's revision ID is `0003_vacancies_clf_status`; alembic column also too short (VARCHAR(32) vs 64)
- **Fix:** Ran `ALTER TABLE alembic_version ALTER COLUMN version_num TYPE VARCHAR(64)` and `UPDATE alembic_version SET version_num = '0003_vacancies_clf_status'` directly on the test DB, then applied remaining migrations (0004, 0005, 0006)
- **Files modified:** None (DB state fix only)
- **Commit:** N/A (infrastructure fix)

**2. [Rule 1 - Bug] Session boundary in new tests**
- **Found during:** Task 1 (TDD GREEN phase)
- **Issue:** Test called `await db.refresh(vacancy)` where `vacancy` was loaded in a different session — SQLAlchemy raises `InvalidRequestError: Instance not persistent within this Session`
- **Fix:** Changed to `refreshed = await db.get(Vacancy, vacancy.id)` to re-fetch in the test session
- **Files modified:** tests/test_matching_job.py
- **Commit:** 6074fb6

## Self-Check: PASSED
