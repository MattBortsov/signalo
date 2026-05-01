# Requirements: TG Vacancy Monitor

**Defined:** 2026-04-27
**Core Value:** Users receive only the vacancies that match their personal filters — no noise, no duplicates, never the same posting twice.

## v1 Requirements

### Sources

- [x] **SRC-01**: Admin can add a Telegram channel as a source (by username or channel_id)
- [x] **SRC-02**: Admin can activate and deactivate a source channel
- [x] **SRC-03**: Admin can trigger manual backfill of last N messages for a channel
- [x] **SRC-04**: System stores channel metadata: channel_id, username, title, is_active, last_message_id, last_checked_at

### Ingestion

- [x] **ING-01**: System polls active source channels via Telethon and stores new messages as raw_messages
- [x] **ING-02**: System tracks last_message_id per channel and only fetches newer messages on subsequent polls
- [x] **ING-03**: Raw messages are deduplicated by (channel_id, telegram_message_id) — no duplicate raw records
- [x] **ING-04**: System handles Telethon FloodWaitError with automatic backoff and retry

### Classification

- [x] **CLS-01**: System applies rule-based prefilter to each raw message, classifying as VACANCY / NOT_VACANCY / AMBIGUOUS
- [x] **CLS-02**: System sends only AMBIGUOUS messages to Gemini 2.5 Flash Lite for structured extraction
- [x] **CLS-03**: Gemini extraction produces: title, company, seniority, work_format, location, salary_min, salary_max, currency, skills (list), contact, apply_url, confidence_score
- [x] **CLS-04**: System stores partial results when extraction confidence is low (nullable fields allowed)

### Vacancies

- [x] **VAC-01**: System stores normalized vacancies with status: new / active / archived / rejected
- [x] **VAC-02**: System deduplicates vacancies cross-channel via xxhash fingerprint on normalize(company + title + text[:300] + contact)
- [x] **VAC-03**: Same posting from multiple channels is stored as one vacancy (fingerprint collision = update source reference, not new record)

### Users

- [x] **USR-01**: User can start the bot with /start and be registered by their Telegram user_id
- [x] **USR-02**: User profile stores: telegram_user_id, username, language, timezone, notifications_enabled, delivery_mode (instant/digest)
- [x] **USR-03**: User can delete their account and all associated data via /delete_me

### Subscriptions

- [x] **SUB-01**: User can create exactly one subscription with a personal filter profile
- [x] **SUB-02**: Subscription filter includes: include_keywords (list), exclude_keywords (list), skills (list), locations (list), work_formats (multi-select: remote/hybrid/office), seniority_levels (multi-select), salary_min (optional, per-currency: USD or RUB), salary_currency
- [x] **SUB-03**: User can view and edit their subscription via /settings (FSM wizard with pre-populated current values)
- [x] **SUB-04**: User can pause subscription via /pause and resume via /resume without losing filter data

### Matching

- [x] **MAT-01**: System matches new vacancies against active subscriptions using hard-filter SQL logic
- [x] **MAT-02**: Hard filters applied in order: exclude_keywords, work_format, seniority, salary_min (if vacancy salary is specified and in matching currency)
- [x] **MAT-03**: Passing vacancies are written to delivery_queue with match metadata (which criteria fired)
- [x] **MAT-04**: System never re-sends a vacancy already in delivery_log for a given user (user_id + vacancy_id unique constraint)

### Delivery

- [x] **DEL-01**: Instant delivery mode: dispatcher sends vacancy from delivery_queue within ~30 seconds of match
- [x] **DEL-02**: Digest delivery mode: APScheduler sends batched matches 1–4x per day per user schedule
- [x] **DEL-03**: Delivery is rate-limited to ≤25 messages/second via token-bucket throttle
- [x] **DEL-04**: On Telegram 429 error, dispatcher pauses queue and retries after retry_after interval without dropping messages
- [x] **DEL-05**: Vacancy card format: title, company, work_format, seniority, salary (or "not specified"), skills, source channel link, "Matched: {criteria list}" explanation line

### Bot UX

- [x] **BOT-01**: Bot supports commands: /start, /settings, /pause, /resume, /digest, /stop, /help
- [x] **BOT-02**: Filter setup uses aiogram 3.x FSM with inline keyboards for multi-select fields (seniority, work_format) and free-text for keywords/skills/location
- [x] **BOT-03**: FSM state persists across bot restarts using RedisStorage
- [x] **BOT-04**: Global /cancel exits any FSM state without leaving user stuck

### Background Jobs

- [x] **JOB-01**: Classification job runs every 2 minutes processing unclassified raw_messages
- [x] **JOB-02**: Matching job runs every 5 minutes processing unmatched new vacancies
- [x] **JOB-03**: Instant delivery dispatcher runs every 30 seconds draining delivery_queue for instant-mode users
- [x] **JOB-04**: Digest dispatcher runs on APScheduler cron, sending batches to digest-mode users

### Infrastructure

- [x] **INF-01**: All services run via docker-compose up (FastAPI, aiogram bot, PostgreSQL, Redis)
- [x] **INF-02**: Alembic migrations run automatically on startup
- [x] **INF-03**: Gemini provider is configurable via env variable (GEMINI_API_KEY, GEMINI_MODEL)

## v2 Requirements

### Multi-Subscription

- **MSUB-01**: User can create up to 5 named subscription profiles
- **MSUB-02**: User can switch between active subscriptions via inline keyboard
- **MSUB-03**: Each subscription has independent pause/resume and delivery mode

### Channel Suggestions

- **SGGST-01**: User can suggest a channel for admin review via /suggest_channel
- **SGGST-02**: Admin can approve or reject pending channel suggestions

### Enhanced Matching

- **EMATCH-01**: Weighted scoring engine with skills overlap and title similarity scoring
- **EMATCH-02**: /myfeed command: on-demand fetch of last 24h matches not yet delivered
- **EMATCH-03**: Skills normalization: lowercase + deduplication before matching

### Admin Web UI

- **ADMIN-01**: React/Vite admin panel for source management, vacancy browsing, user overview
- **ADMIN-02**: Manual vacancy status override (reject false positives, archive spam)
- **ADMIN-03**: Delivery log viewer with retry capability

## Out of Scope

| Feature | Reason |
|---------|--------|
| User-submitted channels (self-serve) | Quality risk; admin-only in v1 for source control |
| Real-time chat / conversational AI UX | Structured FSM is sufficient; AI UX adds hallucination risk |
| Resume / CV upload and matching | Different infrastructure category entirely |
| Global job board scraping (LinkedIn, hh.ru) | Different data layer; Telegram-first is the product angle |
| Public broadcast channel | Defeats personalized matching value proposition |
| Inline bot mode | Complex state; not needed for private chat flow |
| Salary currency normalization / conversion | USD + RUB stored separately; no cross-currency filter |
| React frontend v1 | API-first; admin panel deferred to v2 |

## Traceability

| Requirement | Phase | Status |
|-------------|-------|--------|
| INF-01 | Phase 0: Foundations | Complete |
| INF-02 | Phase 0: Foundations | Complete |
| INF-03 | Phase 1: Schema & Ingestion | Complete |
| SRC-01 | Phase 1: Schema & Ingestion | Complete |
| SRC-02 | Phase 1: Schema & Ingestion | Complete |
| SRC-03 | Phase 1: Schema & Ingestion | Complete |
| SRC-04 | Phase 1: Schema & Ingestion | Complete |
| ING-01 | Phase 1: Schema & Ingestion | Complete |
| ING-02 | Phase 1: Schema & Ingestion | Complete |
| ING-03 | Phase 1: Schema & Ingestion | Complete |
| ING-04 | Phase 1: Schema & Ingestion | Complete |
| CLS-01 | Phase 2: Classification Pipeline | Complete |
| CLS-02 | Phase 2: Classification Pipeline | Complete |
| CLS-03 | Phase 2: Classification Pipeline | Complete |
| CLS-04 | Phase 2: Classification Pipeline | Complete |
| VAC-01 | Phase 7: Matching Correctness & Cleanup | Complete |
| VAC-02 | Phase 2: Classification Pipeline | Complete |
| VAC-03 | Phase 2: Classification Pipeline | Complete |
| USR-01 | Phase 3: Subscriptions & Matching | Complete |
| USR-02 | Phase 3: Subscriptions & Matching | Complete |
| USR-03 | Phase 3: Subscriptions & Matching | Complete |
| SUB-01 | Phase 3: Subscriptions & Matching | Complete |
| SUB-02 | Phase 3: Subscriptions & Matching | Complete |
| SUB-03 | Phase 3: Subscriptions & Matching | Complete |
| SUB-04 | Phase 3: Subscriptions & Matching | Complete |
| MAT-01 | Phase 7: Matching Correctness & Cleanup | Complete |
| MAT-02 | Phase 3: Subscriptions & Matching | Complete |
| MAT-03 | Phase 3: Subscriptions & Matching | Complete |
| MAT-04 | Phase 3: Subscriptions & Matching | Complete |
| BOT-01 | Phase 4: Bot UX & Delivery API | Complete |
| BOT-02 | Phase 4: Bot UX & Delivery API | Complete |
| BOT-03 | Phase 4: Bot UX & Delivery API | Complete |
| BOT-04 | Phase 4: Bot UX & Delivery API | Complete |
| DEL-01 | Phase 4: Bot UX & Delivery API | Complete |
| DEL-05 | Phase 4: Bot UX & Delivery API | Complete |
| DEL-02 | Phase 5: Dispatcher Reliability | Complete |
| DEL-03 | Phase 5: Dispatcher Reliability | Complete |
| DEL-04 | Phase 5: Dispatcher Reliability | Complete |
| JOB-01 | Phase 6: Scheduler & Hardening | Complete |
| JOB-02 | Phase 6: Scheduler & Hardening | Complete |
| JOB-03 | Phase 6: Scheduler & Hardening | Complete |
| JOB-04 | Phase 6: Scheduler & Hardening | Complete |

**Coverage:**
- v1 requirements: 42 total
- Mapped to phases: 42
- Unmapped: 0 ✓

---
*Requirements defined: 2026-04-27*
*Last updated: 2026-04-27 after roadmap revision (Phase 0 added; Phase 4 split into Phase 4 + Phase 5; old Phase 5 renumbered to Phase 6; INF-01/INF-02 moved to Phase 0; observability and quality gates added)*
*Phase 7 update 2026-05-01: VAC-01 + MAT-01 closed (vacancy status transitions new->active in matching cycle; dead digest code consolidated).*
