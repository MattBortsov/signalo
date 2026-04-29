---
phase: 02-classification-pipeline
plan: 01
subsystem: database
tags: [postgres, sqlalchemy, alembic, google-genai, xxhash, pydantic-settings]

# Dependency graph
requires:
  - phase: 01-schema-and-ingestion
    provides: raw_messages and sources tables; migration chain ending at 0002_sources_raw_messages
provides:
  - Alembic migration 0003 adding classification_status enum to raw_messages and creating vacancies table
  - ClassificationStatus and VacancyStatus enums + Vacancy ORM model in shared/models.py
  - google-genai==1.73.1 and xxhash==3.5.0 installed and importable
  - Phase 2 tunable settings: classification_batch_size, confidence_reject_threshold, classification_loop_interval_sec
affects:
  - 02-02-prefilter
  - 02-03-gemini-extractor
  - 02-04-classification-job
  - 03-matching

# Tech tracking
tech-stack:
  added: [google-genai==1.73.1, xxhash==3.5.0]
  patterns:
    - SAEnum with create_type=False in ORM model (migration creates the PG type explicitly)
    - Alembic env.py monkey-patch to widen alembic_version.version_num from VARCHAR(32) to VARCHAR(64)

key-files:
  created:
    - backend/alembic/versions/0003_vacancies_classification_status.py
    - tests/test_phase02_schema.py
  modified:
    - backend/requirements.txt
    - shared/config.py
    - shared/models.py
    - backend/alembic/env.py

key-decisions:
  - "Alembic VARCHAR(32) version_num column is too short for descriptive revision IDs (>32 chars); patched env.py version_table_impl to use VARCHAR(64)"
  - "SAEnum create_type=False on ORM models: migration creates PG enum types explicitly, preventing duplicate-create errors at metadata level"
  - "confidence_reject_threshold=0.5 is a calibration placeholder per Phase 2 plan; empirical calibration against real messages required before Phase 3"

patterns-established:
  - "Phase 2+ ORM enums use ClassificationStatus/VacancyStatus with SAEnum(create_type=False)"
  - "All Phase 2 tunable values live in Settings; no magic numbers in pipeline logic"

requirements-completed: [VAC-01, VAC-02, VAC-03, CLS-04]

# Metrics
duration: 12min
completed: 2026-04-29
---

# Phase 02 Plan 01: Classification Pipeline Foundation Summary

**Vacancies table + ClassificationStatus enum on raw_messages + google-genai/xxhash installed + Phase 2 tunable settings via Alembic migration 0003**

## Performance

- **Duration:** ~12 min
- **Started:** 2026-04-29T19:22:37Z
- **Completed:** 2026-04-29T19:34:00Z
- **Tasks:** 3
- **Files modified:** 6

## Accomplishments

- Installed google-genai==1.73.1 and xxhash==3.5.0 into .venv; added to requirements.txt
- Extended Settings with 5 Phase 2 classification settings (batch_size=50, loop_interval=120s, jitter=15s, confidence_threshold=0.5, request_timeout=30s)
- Added ClassificationStatus/VacancyStatus enums and Vacancy model to shared/models.py with full column set and fingerprint uniqueness constraint
- Created Alembic migration 0003 with upgrade/downgrade for classification_status enum + vacancies table
- All 81 tests pass (10 new schema tests + 71 pre-existing)

## Task Commits

1. **Task 1: Add google-genai + xxhash deps and Phase 2 settings** - `a29b763` (feat)
2. **Task 2: Add Vacancy model + enums + classification_status on RawMessage** - `525d844` (feat)
3. **Task 3: Alembic migration 0003 + alembic_version column widening** - `291197d` (feat)

## Files Created/Modified

- `backend/requirements.txt` - Added google-genai==1.73.1 and xxhash==3.5.0
- `shared/config.py` - Added 5 Phase 2 classification settings
- `shared/models.py` - Added ClassificationStatus, VacancyStatus enums; classification_status on RawMessage; Vacancy model
- `backend/alembic/versions/0003_vacancies_classification_status.py` - Migration creating both PG enum types, classification_status column, vacancies table with indexes
- `backend/alembic/env.py` - Monkey-patch to widen alembic_version.version_num to VARCHAR(64)
- `tests/test_phase02_schema.py` - 10 tests covering model imports, column presence, fingerprint uniqueness, and live migration round-trip

## Decisions Made

- **alembic_version VARCHAR widening:** Alembic hardcodes VARCHAR(32) for the version_num column, which is too short for descriptive IDs like `0003_vacancies_classification_status` (37 chars). Patched `version_table_impl` in env.py to use VARCHAR(64). This is a forward-compatible fix; all existing revision IDs fit in 64 chars.
- **SAEnum create_type=False:** ORM models declare enums with `create_type=False` so SQLAlchemy metadata-level operations don't try to CREATE TYPE; the migration handles type creation explicitly with `checkfirst=True`.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Widened alembic_version.version_num column from VARCHAR(32) to VARCHAR(64)**
- **Found during:** Task 3 (Migration 0003)
- **Issue:** Alembic hardcodes `String(32)` for the version_num column. Revision ID `0003_vacancies_classification_status` is 37 chars, causing `StringDataRightTruncationError` on `UPDATE alembic_version`.
- **Fix:** Monkey-patched `DefaultImpl.version_table_impl` in `backend/alembic/env.py` to return a Table with `String(64)` for version_num. Uses same PrimaryKeyConstraint pattern as original implementation.
- **Files modified:** backend/alembic/env.py
- **Verification:** All 10 phase02 schema tests pass including live migration round-trip and downgrade/upgrade idempotency.
- **Committed in:** `291197d` (Task 3 commit)

---

**Total deviations:** 1 auto-fixed (Rule 1 - bug in alembic column width assumption)
**Impact on plan:** Required for migration to apply at all. No scope creep; fix is narrowly scoped to env.py.

## Issues Encountered

None beyond the alembic_version column issue (documented above as deviation).

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Vacancy table exists with full lifecycle status enum (new/active/archived/rejected) and unique fingerprint constraint
- raw_messages.classification_status column added with default 'pending' and index — ready for prefilter and classification job queries
- google-genai and xxhash importable from .venv
- Settings expose all Phase 2 tunable values
- Migration chain 0001 → 0002 → 0003 valid in both directions
- Ready for 02-02 (prefilter), 02-03 (Gemini extractor), 02-04 (classification job)

---
*Phase: 02-classification-pipeline*
*Completed: 2026-04-29*
