# Architecture

**Analysis Date:** 2026-04-27

## Pattern Overview

**Overall:** Client-Server (REST API) with modular service layer

**Key Characteristics:**
- FastAPI backend with async SQLAlchemy ORM
- Session-based single-user authentication (Telegram MTProto)
- Three external integrations abstracted into dedicated modules
- React 18 frontend with axios HTTP client
- Standardized JSON response format: `{ "data": ..., "error": null }`

## Layers

**Presentation Layer (Frontend):**
- Purpose: Single-page application for parsing, editing, and publishing Telegram content
- Location: `frontend/src/`
- Contains: React components, pages, hooks, API client
- Depends on: Backend API via `/api` routes
- Used by: End user through web browser

**API Layer:**
- Purpose: HTTP endpoints for CRUD operations and integration triggers
- Location: `backend/routers/` (auth.py, channels.py, posts.py, admin.py)
- Contains: FastAPI route handlers, request/response models (Pydantic BaseModel)
- Depends on: Database layer, integration modules (telegram_client, bot_publisher, ai_rewriter)
- Used by: Frontend via axios client

**Service/Business Logic Layer:**
- Purpose: Orchestrate core operations across domain models
- Location: `backend/routers/` handler functions
- Contains: Post fetching, publishing, rewriting, channel management
- Depends on: Data access (database), external integrations
- Used by: API handlers

**Integration Layer:**
- Purpose: Abstract external service calls
- Location: `backend/telegram_client.py`, `backend/bot_publisher.py`, `backend/ai_rewriter.py`
- Contains: Telethon client management, Telegram Bot API calls, OpenAI API calls
- Depends on: Third-party libraries (telethon, httpx, openai)
- Used by: Service layer handlers

**Data Access Layer:**
- Purpose: Database connection and session management
- Location: `backend/database.py`
- Contains: SQLAlchemy async engine, session factory, Base declarative class
- Depends on: SQLAlchemy, asyncpg
- Used by: All handlers that access models

**Model/Domain Layer:**
- Purpose: Define data structures and relationships
- Location: `backend/models.py`
- Contains: SQLAlchemy ORM models (TelegramSession, MyChannel, SourceChannel, Post, PublishLog)
- Depends on: database.py
- Used by: All data access operations

## Data Flow

**Authentication Flow (Phone Code):**

1. User submits phone number → `POST /auth/send-code` → Telethon sends OTP to phone
2. Telethon client stored in `_pending[phone]` dictionary (in-memory, single-user)
3. User submits code → `POST /auth/verify-code` → Telethon signs in, generates StringSession
4. StringSession string persisted to `telegram_sessions` table
5. Telethon client reconnected globally via `telegram_client.init_client()`
6. Response includes `user_id` from Telegram

**Alternative: QR Login Flow:**

1. User initiates → `POST /auth/qr-init` → Creates temporary Telethon client, starts QR login
2. QR login object stored in `_qr_state[token]` with background wait task
3. Background task waits up to 120s for user to scan QR code
4. Frontend polls → `POST /auth/qr-check` → Check if scan completed or need 2FA
5. On completion, same StringSession save and client initialization as phone flow

**Post Fetch & Parse Flow:**

1. User requests fetch → `POST /posts/fetch?source_channel_id=X`
2. Telethon client retrieves messages from source channel (limit 50)
3. Messages grouped by `grouped_id` (Telegram albums) or standalone
4. For each unit (album or single message):
   - Extract text (only one per unit)
   - Download media (photos, videos) to `backend/media/{source_channel_id}/{message_id}/`
   - Check for duplicates via `(source_channel_id, message_id)` unique constraint
   - Create Post record with status "new"
5. Return newly created posts to frontend

**Post Rewrite & Publish Flow:**

1. User edits original text or clicks rewrite → `POST /posts/{post_id}/rewrite`
2. AI rewriter calls OpenAI gpt-4o with optional channel-specific prompt
3. Rewritten text stored, status set to "ready"
4. User selects target channel → `POST /posts/{post_id}/publish?target_channel_id=Y`
5. Bot publisher sends to Telegram Bot API:
   - No media: `sendMessage` with text only
   - 1 media: `sendPhoto` or `sendVideo` with caption
   - 2+ media: `sendMediaGroup` with caption on first item
6. PublishLog record created with source/target channel names, text snippets, media count
7. Post status set to "sent", `sent_at` timestamp recorded
8. Media files remain in `backend/media/` directory (served via `/media` static route)

**State Management:**
- Session state: `TelegramSession` record in database (single user only)
- In-progress auth: `_pending` dict in `auth.py` (phone→(hash, client))
- QR auth state: `_qr_state` dict in `auth.py` (token→{client, qr_login, result})
- Post status progression: new → (ready or discarded) → (sent or remains discarded)

## Key Abstractions

**Telegram Client Wrapper:**
- Purpose: Manage global Telethon client lifecycle and provide query interface
- Examples: `backend/telegram_client.py`
- Pattern: Singleton pattern with module-level `_client` variable
- Functions: `init_client()`, `disconnect_client()`, `get_client()`, `fetch_posts()`, `download_media()`
- Safety: Raises RuntimeError if client not initialized before use

**Bot Publisher Abstraction:**
- Purpose: Convert Post data to Telegram Bot API calls
- Examples: `backend/bot_publisher.py`
- Pattern: Pure async function that handles media format conversion
- Handles: Message composition, file attachment formatting for sendMediaGroup, timeouts (60s)
- Channel ID format: Transforms numeric IDs to `-100{tg_id}` format for Bot API

**AI Rewriter Abstraction:**
- Purpose: Abstract OpenAI API calls for post rewriting
- Examples: `backend/ai_rewriter.py`
- Pattern: Async function with configurable prompt
- Features: Default copywriter prompt, channel-specific prompts via `SourceChannel.prompt`, max_tokens=1000
- Client: Creates new `AsyncOpenAI(api_key)` per call (no connection pooling)

**Response Envelope:**
- Purpose: Standardize all API responses
- Pattern: `{ "data": T | null, "error": string | null }`
- Enforced by: `main.py` exception handler that catches all exceptions
- Frontend helper: `api/client.ts` → `unwrap()` function extracts `.data` or throws on `.error`

**Authentication Guard:**
- Purpose: Verify session exists before allowing route access
- Location: `backend/deps.py` → `require_auth()` dependency
- Mechanism: Query `TelegramSession` where `user_id == settings.allowed_user_id`, return 401 if missing
- Coverage: All non-auth routes include `_=Depends(require_auth)` parameter

## Entry Points

**Backend Server:**
- Location: `backend/main.py`
- Triggers: `uvicorn main:app --reload --port 8000`
- Responsibilities:
  - Create FastAPI app with lifespan context manager
  - Restore Telethon session from DB on startup
  - Register CORS middleware (allow localhost:5173 by default)
  - Mount routers: /api/auth, /api/channels, /api/posts, /api/admin
  - Mount static file server at /media for downloaded content
  - Register global exception handler to wrap responses in envelope format
  - Disconnect Telethon client on shutdown

**Frontend Application:**
- Location: `frontend/src/main.tsx` → `frontend/src/App.tsx`
- Triggers: `npm run dev` (Vite dev server on localhost:5173)
- Responsibilities:
  - Check auth status on mount
  - Route to Login, Dashboard, or Admin based on authentication state
  - Manage global auth state (passed via props)

**Login Page:**
- Location: `frontend/src/pages/Login.tsx`
- Triggers: Displayed when `authed === false`
- Responsibilities: QR and phone code login flows via auth endpoints

**Dashboard Page:**
- Location: `frontend/src/pages/Dashboard.tsx`
- Triggers: Displayed when `authed === true` and path=/
- Responsibilities:
  - Load my channels and source channel trees
  - Fetch posts from selected source channel
  - Show post grid with status badges
  - Enable post editing/rewriting/publishing/discarding
  - Manage channel and source channel CRUD

**Admin Page:**
- Location: `frontend/src/pages/Admin.tsx`
- Triggers: Displayed when `authed === true` and path=/admin
- Responsibilities: View publish logs and aggregated statistics

## Error Handling

**Strategy:** Centralized exception handling in FastAPI app

**Patterns:**
- HTTPException with explicit status codes (400, 401, 403, 404, 502)
- Telegram-specific errors caught in routers: `SessionPasswordNeededError`, general `Exception`
- All exceptions wrapped in response envelope: `{ "data": null, "error": "message" }`
- Frontend catches via axios and throws from `unwrap()` to propagate to React error boundaries (if present)

**Common HTTP Status Codes:**
- 200: Success
- 400: Invalid input (channel not found, malformed request)
- 401: Not authenticated (missing TelegramSession)
- 403: Permission denied (non-allowed user_id attempting auth)
- 404: Resource not found (post, channel, session)
- 502: Upstream error (Telegram Bot API failure)

## Cross-Cutting Concerns

**Logging:** 
- No structured logging library; uses Python print() statements
- Debug output: `[startup] Could not restore Telegram session: {e}` in lifespan

**Validation:**
- Request bodies: Pydantic BaseModel (auth.py, channels.py, posts.py)
- Business logic: Manual checks (e.g., user_id == allowed_user_id)

**Authentication:**
- Mechanism: Session-based with single allowed user
- Requirement: Every protected route checks `TelegramSession.user_id == settings.allowed_user_id`
- Token type: Telegram StringSession (serialized MTProto session)

**Media Handling:**
- Download location: `backend/media/{source_channel_id}/{message_id}/{filename}`
- Served at: `/media/{relative_path}` via FastAPI StaticFiles
- Rate limiting: `asyncio.sleep(0.3)` between downloads to avoid Telegram flood ban
- Cleanup: Media files persist indefinitely (no automatic deletion)

**Database Transactions:**
- Pattern: Async session auto-commits at scope exit via `async with async_session_factory()`
- Manual commits: Explicit `await db.commit()` after write operations
- Rollback: Not explicitly handled; exceptions bubble up

---

*Architecture analysis: 2026-04-27*
