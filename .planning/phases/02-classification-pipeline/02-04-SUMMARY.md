---
phase: 02-classification-pipeline
plan: "04"
subsystem: classification
tags: [job-pipeline, dedup, fingerprint, scheduler, vacancies-api, idempotency]

# Dependency graph
requires:
  - phase: 02-classification-pipeline/02-02
    provides: classify_text() prefilter
  - phase: 02-classification-pipeline/02-03
    provides: extract_vacancy(), compute_fingerprint(), GeminiExtractionError
  - phase: 02-classification-pipeline/02-01
    provides: Vacancy model, ClassificationStatus, VacancyStatus, settings fields
provides:
  - classify_message() end-to-end pipeline with 6 action outcomes
  - run_classification_cycle() batch processor
  - run_classification_loop() + start_classification_task() lifespan task
  - GET /api/vacancies and GET /api/vacancies/{id} admin endpoints
  - VacancyOut Pydantic schema
affects: [03-matching-pipeline]

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "Never-raise classify_message: all exceptions caught, wrapped in result.error"
    - "IntegrityError race pattern: flush → rollback → re-fetch by fingerprint → duplicate_skipped"
    - "Dual-task lifespan: both polling and classification tasks cancelled in loop"
    - "Status filter via VacancyStatus enum parse in router"

key-files:
  created:
    - backend/classification/job.py
    - backend/classification/scheduler.py
    - backend/schemas/vacancies.py
    - backend/routers/vacancies.py
    - tests/test_classification_job.py
    - tests/test_vacancies_api.py
  modified:
    - backend/main.py

key-decisions:
  - "classify_message never raises: all exception paths wrapped in ClassificationJobResult.error so the batch loop always continues"
  - "IntegrityError on vacancy insert treated as race: rollback + re-fetch fingerprint = duplicate_skipped (not error)"
  - "start_classification_task returns None when GEMINI_API_KEY empty — logs classifier.disabled instead of spinning with errors"

requirements-completed: [CLS-01, CLS-02, CLS-03, CLS-04, VAC-01, VAC-02, VAC-03]

# Metrics
duration: 7min
completed: 2026-04-29
---

# Phase 02 Plan 04: Classification Job + Scheduler + Vacancies API Summary

**classify_message() end-to-end pipeline wiring prefilter → Gemini → fingerprint dedup → vacancy insert, plus classification scheduler loop as second asyncio.Task and admin GET /api/vacancies endpoints**

## Performance

- **Duration:** ~7 min
- **Started:** 2026-04-29T20:01:18Z
- **Completed:** 2026-04-29T20:08:00Z
- **Tasks:** 3
- **Files modified:** 7

## Accomplishments

- `backend/classification/job.py` — classify_message() with 6 action outcomes; run_classification_cycle() batch processor; ClassificationJobResult dataclass with to_dict()
- `backend/classification/scheduler.py` — run_classification_loop() mirrors polling loop; start_classification_task() returns None when GEMINI_API_KEY missing
- `backend/main.py` — lifespan now starts and cancels both polling and classification tasks
- `backend/schemas/vacancies.py` — VacancyOut Pydantic model (20 fields, from_attributes=True)
- `backend/routers/vacancies.py` — GET /api/vacancies (list + filter + pagination) and GET /api/vacancies/{id} (admin-only)
- 8+5 = 13 new integration tests; full suite 122/122 pass

## Task Commits

1. **Task 1 RED: Failing tests for classify_message** — `f47c18e` (test)
2. **Task 1 GREEN: Implement classify_message pipeline** — `3818ef8` (feat)
3. **Task 2: Classification scheduler + lifespan integration** — `03a28a8` (feat)
4. **Task 3 RED: Failing tests for vacancies API** — `c526b30` (test)
5. **Task 3 GREEN: Vacancies admin API** — `737be36` (feat)

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Alembic version_num column too narrow on test DB (port 5432)**
- **Found during:** Task 1 RED phase (tests ERRORing on schema migration)
- **Issue:** alembic_version.version_num was VARCHAR(32) on the port-5432 test DB; revision ID `0003_vacancies_classification_status` is 38 chars
- **Fix:** One-off `ALTER TABLE alembic_version ALTER COLUMN version_num TYPE VARCHAR(64)` on the test DB; env.py already had the patch for new installations
- **Files modified:** None (DDL fix on live test DB)
- **Commit:** n/a (infrastructure fix)

## Issues Encountered

None beyond the alembic column width fix above.

## User Setup Required

None — Gemini API key already configured in existing settings; classifier.disabled logs if absent.

## Next Phase Readiness

- Phase 03 (matching pipeline) can query Vacancy rows via `select(Vacancy).where(Vacancy.status == VacancyStatus.new)`
- GeminiExtractionError and confidence_reject_threshold semantics are stable
- Vacancies API provides admin visibility into CLS-04 rejected rows via `?status=rejected`
- No blockers

---
*Phase: 02-classification-pipeline*
*Completed: 2026-04-29*

## Self-Check: PASSED

- backend/classification/job.py: FOUND
- backend/classification/scheduler.py: FOUND
- backend/schemas/vacancies.py: FOUND
- backend/routers/vacancies.py: FOUND
- tests/test_classification_job.py: FOUND
- tests/test_vacancies_api.py: FOUND
- All task commits verified: f47c18e, 3818ef8, 03a28a8, c526b30, 737be36
- Full test suite: 122/122 passed
