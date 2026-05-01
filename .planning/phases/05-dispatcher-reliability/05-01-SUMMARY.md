---
phase: 05-dispatcher-reliability
plan: "01"
subsystem: schema-and-config
tags: [alembic, migration, settings, test-stubs, wave-0]
dependency_graph:
  requires: [04-03]
  provides: [0006_dispatcher_reliability migration, token_bucket_rate, max_delivery_retries, digest_check_interval_sec, test entry points for DEL-02/03/04]
  affects: [05-02, 05-03]
tech_stack:
  added: [apscheduler==3.11.2 (pinned, not yet imported)]
  patterns: [Alembic column addition, Settings direct fields + alias properties, xfail test stubs]
key_files:
  created:
    - backend/alembic/versions/0006_dispatcher_reliability.py
    - tests/test_migration_0006.py
    - tests/test_token_bucket.py (pre-existing, verified)
    - tests/test_digest_loop.py (pre-existing, verified)
  modified:
    - shared/models.py (digest_schedule default fixed to '09:00,21:00')
    - shared/config.py (added direct fields: token_bucket_rate=25, max_delivery_retries=3, digest_check_interval_sec=60)
    - bot/requirements.txt (added apscheduler==3.11.2)
    - tests/test_delivery_loop.py (added test_429_retry and test_max_retries_marks_failed stubs)
decisions:
  - Migration revision named 0006_dispatcher_reliability replacing prior 0006_digest_retry naming
  - digest_schedule server_default set to '09:00,21:00' (two daily slots per Phase 5 design)
  - Settings exposes direct fields (not just alias properties) for token_bucket_rate/max_delivery_retries/digest_check_interval_sec
  - test_429_retry and test_max_retries_marks_failed added as xfail stubs alongside existing passing tests
metrics:
  duration: "15min"
  completed_date: "2026-05-01"
  tasks_completed: 2
  files_changed: 8
---

# Phase 05 Plan 01: Schema Foundation, Config Knobs, and Test Stubs Summary

Wave 0 foundation for Phase 5 dispatcher reliability: Alembic migration 0006 adding `digest_schedule` and `retry_count` columns, three Phase 5 Settings fields, and four test files with named entry points for DEL-02/03/04.

## What Was Built

### Migration 0006

`backend/alembic/versions/0006_dispatcher_reliability.py`:
- `revision = "0006_dispatcher_reliability"`
- `down_revision = "0005_opp_cats_prefs"`
- Adds `users.digest_schedule TEXT NOT NULL DEFAULT '09:00,21:00'`
- Adds `delivery_queue.retry_count INTEGER NOT NULL DEFAULT 0`
- Downgrade drops both columns in reverse order

### ORM Model Updates

`shared/models.py`:
- `User.digest_schedule: Mapped[str]` — String(64), server_default `"09:00,21:00"`
- `DeliveryQueue.retry_count: Mapped[int]` — Integer, server_default `"0"`

### Settings Additions

`shared/config.py` — new direct fields in `# Dispatcher reliability (Phase 5)` section:
- `token_bucket_rate: int = 25` (tokens per second, DEL-03)
- `max_delivery_retries: int = 3` (per-item 429 retry cap, DEL-04)
- `digest_check_interval_sec: int = 60` (digest loop tick, DEL-02)

### Test Files

| File | Status | Tests |
|------|--------|-------|
| tests/test_migration_0006.py | New | test_users_has_digest_schedule_column, test_delivery_queue_has_retry_count_column |
| tests/test_token_bucket.py | Pre-existing (real impl) | test_acquire_within_rate_does_not_sleep, test_acquire_beyond_rate_delays (+2 more) |
| tests/test_digest_loop.py | Pre-existing (real impl) | test_parse_digest_schedule_*, test_is_digest_due_* |
| tests/test_delivery_loop.py | Extended | +test_429_retry (xfail), +test_max_retries_marks_failed (xfail) |

### Bot Requirements

`bot/requirements.txt`: pinned `apscheduler==3.11.2` (reserved for Phase 6, not imported in Phase 5).

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Migration revision ID and filename mismatch**
- **Found during:** Task 1 verification
- **Issue:** Existing migration file was `0006_digest_schedule_retry_count.py` with `revision = "0006_digest_retry"` — did not match plan's required `"0006_dispatcher_reliability"` revision ID
- **Fix:** Created new `0006_dispatcher_reliability.py` with correct revision ID and removed old file
- **Commit:** da1b947

**2. [Rule 1 - Bug] digest_schedule server_default was '09:00' instead of '09:00,21:00'**
- **Found during:** Task 1 verification
- **Issue:** Both migration and ORM model had single-slot default; plan requires two daily slots
- **Fix:** Updated server_default to `"09:00,21:00"` in both migration and shared/models.py
- **Commit:** da1b947

**3. [Context note] test_token_bucket.py and test_digest_loop.py already had real tests**
- Pre-existing files had working tests against real implementations (bot.delivery.token_bucket.TokenBucket, bot.delivery.digest). These are more advanced than the xfail stubs the plan specified — retained as-is since they exceed requirements.

## Self-Check: PASSED

All created files verified on disk. Commit da1b947 confirmed in git log.
