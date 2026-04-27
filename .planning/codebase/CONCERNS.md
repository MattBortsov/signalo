# Codebase Concerns

**Analysis Date:** 2026-04-27

## Tech Debt

**Global Client State with In-Memory Dictionaries:**
- Issue: Auth flow uses module-level dictionaries `_pending` and `_qr_state` in `routers/auth.py` to store client instances and state. These are not persisted, not cleaned up on errors, and will leak memory if multiple concurrent auth flows fail or timeout.
- Files: `backend/routers/auth.py` (lines 18, 21, 73-105)
- Impact: Memory leaks with concurrent auth attempts, no timeout enforcement on stale states, difficult to debug hung login sessions.
- Fix approach: Implement proper session lifecycle management with timeout-based cleanup (e.g., background task that removes stale entries after 2 hours), or switch to Redis-backed distributed session store.

**SQLAlchemy Session Cleanup in Exception Paths:**
- Issue: `routers/auth.py` lines 47-49 delete pending state but don't guarantee session cleanup if disconnection throws an exception. Similar pattern in multiple routers where `db.commit()` is not wrapped in try/finally blocks.
- Files: `backend/routers/auth.py` (lines 43-68, 146-161, 191-207), `backend/routers/posts.py` (lines 86-99)
- Impact: Async resources (TelegramClient connections) left open if commit fails; database connection pool exhaustion over time.
- Fix approach: Use try/finally or async context managers for all db.commit() calls; add connection pool monitoring.

**Type Annotations Missing on Module-Level Variables:**
- Issue: `telegram_client.py` line 9 uses `_client: Optional[TelegramClient] = None` but doesn't validate state transitions; functions check `is_connected()` without guaranteeing the check wasn't stale by the time it's used.
- Files: `backend/telegram_client.py` (lines 9, 27-30)
- Impact: Race condition if multiple coroutines call `get_client()` simultaneously and one is still initializing; returns stale disconnected client.
- Fix approach: Add async lock around client initialization; use asyncio.Lock() to serialize all init/disconnect/get calls.

**Direct File Operations Without Resource Cleanup:**
- Issue: `bot_publisher.py` lines 41, 55-56 open file handles in a loop but only close them in finally block. If httpx.post() fails before finally, file descriptor leak occurs.
- Files: `backend/bot_publisher.py` (lines 35-56)
- Impact: File descriptor exhaustion if media publication fails on high-volume channels.
- Fix approach: Use context managers (`with open()`) for all file operations; consider streaming uploads instead of loading entire files into memory.

## Known Bugs

**Incorrect Channel ID Format for sendMediaGroup:**
- Symptoms: Media group publishing may fail silently if channel ID format is wrong; no validation or error logging.
- Files: `backend/routers/posts.py` (line 198)
- Trigger: Publish a post with multiple media items to a channel. The `-100` prefix is hardcoded but may not apply to all channel types.
- Workaround: Currently works for channels only; private groups/supergroups with different ID formats will silently fail.

**Media Download Path Traversal Not Validated:**
- Symptoms: Downloaded media paths use `os.path.relpath()` which can escape the media directory if channel_id or message_id are crafted.
- Files: `backend/routers/posts.py` (line 82)
- Trigger: Fetch posts from a source channel with specially crafted message structure.
- Workaround: None; paths are assumed valid from Telethon.

**Frontend Error Handling Swallows Errors:**
- Symptoms: `.catch(() => {})` in `pages/Dashboard.tsx` line 40 silently fails to load channels; user sees blank sidebar.
- Files: `frontend/src/pages/Dashboard.tsx` (line 40)
- Trigger: Network error or auth failure on initial load.
- Workaround: Manual page refresh; no error notification shown.

**Post Status Transitions Not Validated:**
- Symptoms: A post can transition from `sent` → `new` (via patch) or `discarded` → `ready` (via rewrite), creating inconsistent state.
- Files: `backend/routers/posts.py` (lines 152-170, 121-149)
- Trigger: PATCH endpoint with rewritten_text can change status if original was new; no state machine enforcement.
- Workaround: None; UI prevents this but API doesn't enforce it.

## Security Considerations

**Session String Stored in Plaintext:**
- Risk: Telegram session strings are symmetric encryption keys (MT Proto session secrets). Storing them in `telegram_sessions` table in plaintext means database compromise = account takeover.
- Files: `backend/models.py` (line 14), `backend/routers/auth.py` (line 52)
- Current mitigation: None.
- Recommendations: Encrypt session strings with a master key from KMS/Vault before storing; rotate keys regularly; implement access control on database.

**No Rate Limiting on Auth Endpoints:**
- Risk: `/api/auth/send-code`, `/api/auth/verify-code`, `/api/auth/resend-sms` can be brute-forced with no throttling.
- Files: `backend/routers/auth.py` (lines 166-189)
- Current mitigation: Single-user app (checked at finish_auth), but still exploitable.
- Recommendations: Implement per-IP rate limiting (use FastAPI SlowAPI or similar); add exponential backoff on failed attempts; log failed auth attempts.

**No Input Validation on Media Filenames:**
- Risk: Downloaded media files use raw filenames from Telegram without sanitization; could create files with path traversal sequences like `../../../etc/passwd`.
- Files: `backend/telegram_client.py` (line 46, 53)
- Current mitigation: Telethon returns sanitized paths, but no explicit validation in application code.
- Recommendations: Validate all downloaded paths against a whitelist directory; use `pathlib.Path.resolve()` and `is_relative_to()` to verify containment.

**OpenAI API Key Logged in Exception Messages:**
- Risk: If OpenAI request fails, `str(exc)` in main.py line 65 could contain the API key in error response details.
- Files: `backend/main.py` (lines 55-66), `backend/routers/posts.py` (lines 141-144)
- Current mitigation: None.
- Recommendations: Sanitize exception messages; never log full traceback with env var values; use structured logging with redaction.

**CORS Allows All Methods/Headers:**
- Risk: `main.py` line 50 uses `allow_methods=["*"]` and `allow_headers=["*"]`, which is overly permissive.
- Files: `backend/main.py` (lines 46-52)
- Current mitigation: Single-user app with hardcoded allowed_user_id.
- Recommendations: Restrict to GET, POST, PATCH, DELETE only; whitelist necessary headers.

**No HTTPS Enforcement:**
- Risk: Frontend sends session cookies over HTTP to localhost in dev; production deployment to non-HTTPS will leak session tokens.
- Files: `backend/main.py` (lines 46-52), `backend/config.py` (line 12)
- Current mitigation: None.
- Recommendations: Add environment-based settings for secure cookies; enforce HTTPS in production; use SameSite=Strict on session cookies.

## Performance Bottlenecks

**Synchronous Sleep in Post Fetch Loop:**
- Problem: `telegram_client.py` line 57 calls `await asyncio.sleep(0.3)` after every single media file download, even if the user fetches 50 posts. If each post has 3 media files, that's 45 seconds of sleep.
- Files: `backend/telegram_client.py` (lines 33-58)
- Cause: Hardcoded sleep to avoid Telegram flood limits; not configurable; applied even in low-volume scenarios.
- Improvement path: Make sleep duration configurable; batch downloads and apply sleep between batches, not per-file; implement exponential backoff only on flood errors.

**N+1 Query in Source Channel Load:**
- Problem: `frontend/src/pages/Dashboard.tsx` lines 35-38 loads all channels, then issues one query per channel sequentially. If user has 20 target channels, that's 21 queries instead of 1.
- Files: `frontend/src/pages/Dashboard.tsx` (lines 29-41), `backend/routers/channels.py` (lines 77-87)
- Cause: Frontend uses Promise.all but backend endpoint doesn't support batch loading; naive loop.
- Improvement path: Add batch endpoint like `/channels/sources/batch?channel_ids=1,2,3` or move to GraphQL; use database JOIN in query.

**Media Files Not Cleaned Up:**
- Problem: `backend/media/` directory grows indefinitely as posts are downloaded. No cleanup on post deletion, channel deletion, or periodic cleanup job.
- Files: `backend/routers/posts.py` (lines 71-84), `backend/models.py` (lines 49-66)
- Cause: File deletion not implemented; only database records are removed.
- Improvement path: Add background task (Celery, APScheduler) to clean up orphaned media files; implement soft delete with TTL.

**OpenAI Request Blocks Entire Backend:**
- Problem: `/posts/{post_id}/rewrite` makes synchronous OpenAI API call (max_tokens=1000, no timeout). If OpenAI is slow/down, entire FastAPI event loop blocks.
- Files: `backend/ai_rewriter.py` (lines 11-23), `backend/routers/posts.py` (lines 121-149)
- Cause: No request timeout; no async queue; blocking await.
- Improvement path: Add timeout of 30s max; implement request queue with Celery to offload; add retry logic with exponential backoff.

**No Connection Pooling Tuning:**
- Problem: `database.py` line 7 creates async engine with default pool_size and max_overflow. Under concurrent load (multiple media downloads, multiple rewrites), connection pool may be exhausted.
- Files: `backend/database.py` (lines 1-8)
- Cause: No explicit pool configuration.
- Improvement path: Set pool_size=20, max_overflow=20 for single-user app; add echo_pool=True to monitor; implement connection health checks.

## Fragile Areas

**Auth State Machine Not Enforced:**
- Files: `backend/routers/auth.py`
- Why fragile: Multiple parallel login attempts can corrupt `_pending` state. If client A disconnects while client B is verifying, client B's session is lost. No locking prevents race conditions.
- Safe modification: Add asyncio.Lock per phone number; validate state transitions (pending → verified → done, not backwards); add state version checking.
- Test coverage: No tests for concurrent auth flows; no tests for timeout/cleanup.

**Media Publication All-or-Nothing:**
- Files: `backend/bot_publisher.py`, `backend/routers/posts.py` (lines 173-228)
- Why fragile: If Telegram Bot API call fails mid-request, files are already open. If one media item fails in sendMediaGroup, entire group fails but partial state may be committed to DB.
- Safe modification: Validate all files exist and are readable before opening; wrap sendMediaGroup in transaction; implement partial retry logic.
- Test coverage: No tests for API failures; no tests for partial media failures.

**Prompt Injection via Channel Prompt:**
- Files: `backend/models.py` (line 43), `backend/routers/posts.py` (lines 136-144), `backend/ai_rewriter.py`
- Why fragile: User can set `prompt` on source channels, which is injected directly into OpenAI system message. A malicious prompt can jailbreak the rewriter or extract information.
- Safe modification: Validate prompt length (max 1000 chars); add guardrails (e.g., "You must preserve the original message structure"); use prompt templates with parameterization.
- Test coverage: No tests for prompt injection; no input validation.

**Post Rewriting Without Idempotency:**
- Files: `backend/routers/posts.py` (lines 121-149)
- Why fragile: Calling `/posts/{post_id}/rewrite` twice will call OpenAI twice, wasting money. Status changes to "ready" so UI hides the button, but API doesn't prevent it.
- Safe modification: Check status == "new" before calling rewrite; idempotent by returning cached rewritten_text if status already ready.
- Test coverage: No tests; no protection against accidental re-rewrites.

## Scaling Limits

**Single TelegramClient Instance:**
- Current capacity: 1 concurrent parse operation (Telethon client is not thread-safe).
- Limit: If two channels need parsing simultaneously, second request waits for first to complete.
- Scaling path: Use connection pooling (multiple StringSession clients) or switch to MTProto lib that supports async multiplexing; implement request queue.
- Files: `backend/telegram_client.py` (lines 9, 27-30), `backend/main.py` (lines 31-35)

**Database Connection Pool Too Small:**
- Current capacity: Default (5 connections) for SQLAlchemy async engine.
- Limit: With N concurrent requests, only 5 can access database; rest queue. If rewrite takes 30s and 10 requests come in, 5 timeout waiting for DB.
- Scaling path: Tune pool_size based on expected concurrency; use read replicas for GET queries.
- Files: `backend/database.py` (line 7)

**Media Storage Local Filesystem Only:**
- Current capacity: Limited by available disk space on server.
- Limit: Large media files (videos) will quickly fill disk; no cleanup mechanism.
- Scaling path: Migrate to object storage (S3/GCS) with lifecycle policies; implement media expiration.
- Files: `backend/main.py` (line 70-71), `backend/routers/posts.py` (lines 71-84)

**OpenAI Token Budget No Limit:**
- Current capacity: Unlimited API calls to OpenAI; costs scale with post volume.
- Limit: If user misconfigures and auto-fetches all posts, bill could be thousands of dollars per day.
- Scaling path: Add per-user token budget tracking; implement rate limiting; add dry-run mode for large rewrites.
- Files: `backend/ai_rewriter.py` (lines 11-23), `backend/routers/posts.py` (lines 121-149)

## Dependencies at Risk

**Telethon 1.36.0 (Last 1.x Release):**
- Risk: No more updates; MTProto protocol changes could break library. Already behind latest (1.39+).
- Impact: Cannot handle new Telegram API changes; security vulnerabilities not patched.
- Migration plan: Upgrade to latest Telethon 1.39+; test QR login and session restoration; if breaking changes exist, evaluate pyrogram as alternative.
- Files: `backend/requirements.txt` (line 3), all telegram_client.py, auth.py usage.

**OpenAI 1.30.0 (Pinned Old Version):**
- Risk: Missing improvements, bug fixes in latest (1.50+); API changes may break compatibility.
- Impact: Missing streaming support, new model versions unavailable, potential bugs.
- Migration plan: Upgrade to openai==1.50+; test gpt-4o still works; add support for streaming responses if needed.
- Files: `backend/requirements.txt` (line 5), `backend/ai_rewriter.py`.

**Python PostgreSQL Ecosystem Drift:**
- Risk: `psycopg2-binary` 2.9.9 is old; no longer recommended (use psycopg 3). `asyncpg` and SQLAlchemy versions may have compatibility drift.
- Impact: Security vulnerabilities in psycopg2; potential deadlocks in asyncpg; missing performance improvements.
- Migration plan: Remove psycopg2-binary (not needed with asyncpg); upgrade asyncpg to latest; test with Python 3.12+.
- Files: `backend/requirements.txt` (lines 6, 8).

## Missing Critical Features

**No Backup/Export of Settings:**
- Problem: If database is lost, all channel mappings, prompts, and publish logs are gone. No way to export/backup configuration.
- Blocks: Disaster recovery; migration between servers.
- Suggested solution: Add `/admin/export` endpoint that exports all channels, prompts, and logs as JSON; add `/admin/import` to restore; implement automated daily backups of database.

**No Rate Limiting on Telegram Parsing:**
- Problem: User can spam `/posts/fetch` endpoint to download 1000s of messages, triggering Telegram flood limits and potentially getting account banned.
- Blocks: Safe high-volume parsing; multi-channel continuous sync.
- Suggested solution: Add request queue with rate limiting (1 fetch per 10s); implement exponential backoff on Telegram 420 errors; show estimated time in UI.

**No Scheduling/Automation:**
- Problem: Every action (fetch, rewrite, publish) is manual. No way to auto-fetch new posts or auto-publish ready posts on a schedule.
- Blocks: Autonomous content distribution; nighttime processing.
- Suggested solution: Add APScheduler; add job definitions (e.g., "fetch channel X every hour"); add pause/resume controls; add job history.

**No Post Versioning/Audit Trail:**
- Problem: No way to see who changed a post's rewritten_text or when. If user accidentally modifies a post before publishing, original is lost.
- Blocks: Audit requirements; content recovery.
- Suggested solution: Implement soft deletes; add post_versions table with user_id/timestamp; implement "undo" for recent changes.

## Test Coverage Gaps

**Untested Auth Flows:**
- What's not tested: QR login with 2FA; phone code login with SMS; session restoration on startup; concurrent auth attempts.
- Files: `backend/routers/auth.py` (all endpoints), `backend/main.py` (lines 20-41)
- Risk: Auth can silently fail; QR login state corruption if two users scan simultaneously; no regression detection.
- Priority: High

**Untested Media Operations:**
- What's not tested: Media download failures (network error, permission denied); file descriptor leaks; sendMediaGroup with various counts (0, 1, 5, 100 items).
- Files: `backend/telegram_client.py`, `backend/bot_publisher.py`, `backend/routers/posts.py` (media handling)
- Risk: Silent media failures; file leaks under load; publishing with wrong format.
- Priority: High

**Untested Database Integrity:**
- What's not tested: Foreign key constraints (delete cascade behavior); unique constraints on (source_channel_id, message_id); transaction rollback scenarios.
- Files: `backend/models.py` (all models), `backend/routers/` (all commit paths)
- Risk: Data corruption; orphaned records; duplicate posts.
- Priority: Medium

**Untested OpenAI Integration:**
- What's not tested: API timeouts; malformed responses; invalid tokens; billing errors.
- Files: `backend/ai_rewriter.py`, `backend/routers/posts.py` (rewrite endpoint)
- Risk: Silent rewrite failures; stale cache; user confusion.
- Priority: Medium

**Untested Frontend State Management:**
- What's not tested: Concurrent post edits; rapid channel switching; network errors during publish; browser storage corruption.
- Files: `frontend/src/pages/Dashboard.tsx` (all state), `frontend/src/components/PostEditor.tsx`
- Risk: UI corruption; race conditions; lost edits.
- Priority: Medium

---

*Concerns audit: 2026-04-27*
