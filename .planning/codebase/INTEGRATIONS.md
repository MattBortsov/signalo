# External Integrations

**Analysis Date:** 2026-04-27

## APIs & External Services

**Telegram Client API (MTProto):**
- Service: Telegram MTProto protocol
- What it's used for: Parse public Telegram channels, fetch posts, download media (photos/videos)
- SDK/Client: `telethon` 1.36.0
- Auth: `TELEGRAM_API_ID` and `TELEGRAM_API_HASH` environment variables (from https://my.telegram.org)
- Implementation: `backend/telegram_client.py`
- Session storage: `TelegramSession` table in database (StringSession format)
- Functions:
  - `fetch_posts(client, username, limit)` - Retrieve messages from public channels
  - `download_media(client, message, save_dir)` - Download photo/video media with 0.3s throttle between files
  - `init_client(session_string, api_id, api_hash)` - Initialize global Telethon client
  - `disconnect_client()` - Cleanup on app shutdown

**Telegram Bot API (HTTP):**
- Service: Telegram Bot API (HTTPS)
- What it's used for: Publish rewritten posts to target channels (sendMessage, sendPhoto, sendVideo, sendMediaGroup)
- SDK/Client: Raw `httpx` async HTTP client (no official library used)
- Auth: `TELEGRAM_BOT_TOKEN` environment variable
- Base URL: `https://api.telegram.org/bot{token}`
- Implementation: `backend/bot_publisher.py`
- Functions:
  - `publish_post(channel_tg_id, text, media_paths, media_types, bot_token)` - Main publish function
  - Supports three publish modes:
    - Text-only: `POST /sendMessage`
    - Single media: `POST /sendPhoto` or `POST /sendVideo`
    - Multiple media: `POST /sendMediaGroup` (caption on first item only)
  - Channel IDs use `-100` prefix (e.g., `-1001234567890`)
  - Parse mode: Markdown
  - Timeout: 60 seconds
  - Note: Bot must be admin in all target channels

**OpenAI API (HTTPS):**
- Service: OpenAI GPT API
- What it's used for: AI rewriting of Telegram posts with custom prompts per source channel
- SDK/Client: `openai` 1.30.0 (AsyncOpenAI)
- Auth: `OPENAI_API_KEY` environment variable
- Model: `gpt-4o`
- Implementation: `backend/ai_rewriter.py`
- Function: `rewrite_post(text, api_key, prompt)` - Async chat completion
- Configuration:
  - `max_tokens`: 1000
  - System role: Default copywriter prompt or custom per source channel
  - User role: Original post text
- Custom prompts: Stored in `SourceChannel.prompt` column, allows per-channel rewrite instructions

## Data Storage

**Databases:**
- PostgreSQL 12+ (async mode)
- Connection: `DATABASE_URL` environment variable format: `postgresql+asyncpg://user:password@localhost:5432/telegram_parser`
- Client: SQLAlchemy 2.0.30 async ORM
- Driver: asyncpg 0.29.0 for high-performance async queries
- Database name: `telegram_parser`

**File Storage:**
- Local filesystem only
- Location: `backend/media/{source_channel_id}/{message_id}/`
- Served via FastAPI StaticFiles at `/media/...` endpoint
- File types: Photos (.jpg, .png, etc.) and videos (.mp4, etc.)
- Cleanup: Files persist in media directory (no auto-cleanup)

**Caching:**
- None (in-memory Telethon session only)

## Authentication & Identity

**Auth Provider:**
- Custom Telegram phone-based authentication

**Implementation Approach:**
- Phone number → OTP verification → StringSession generation
- Session string stored in `telegram_sessions` table
- Single-user enforcement: All requests validated against `ALLOWED_USER_ID` from environment
- Session-based: Stored session strings restored from DB on app startup
- QR code login support: Using qrcode.react on frontend
- Endpoints:
  - `POST /api/auth/send_code` - Request OTP
  - `POST /api/auth/verify_code` - Submit OTP and login
  - `POST /api/auth/verify_password` - 2FA password verification
  - `POST /api/auth/qr_token` - QR code login token

**Authorization:**
- Every non-auth endpoint checks for valid session with `user_id == ALLOWED_USER_ID`
- Returns 401 if no valid session found

## Monitoring & Observability

**Error Tracking:**
- None (production monitoring not implemented)

**Logs:**
- Console output only
- Exception handler in `main.py` returns standardized JSON response: `{ "data": null, "error": "message" }`
- Alembic logging configured for INFO level
- SQLAlchemy logging disabled (echo=False)

## CI/CD & Deployment

**Hosting:**
- Self-hosted model (single-user web service)
- Local development: Uvicorn dev server on port 8000

**CI Pipeline:**
- None detected

**Deployment:**
- Manual: Run migrations then start Uvicorn server
- Docker: Not configured

## Environment Configuration

**Required env vars:**
- `TELEGRAM_API_ID` - Numeric Telegram app ID
- `TELEGRAM_API_HASH` - Telegram app hash string
- `TELEGRAM_BOT_TOKEN` - Bot token string (starts with numbers and colon)
- `OPENAI_API_KEY` - OpenAI API key
- `DATABASE_URL` - PostgreSQL connection string with asyncpg driver
- `ALLOWED_USER_ID` - Numeric Telegram user ID (only user allowed to log in)

**Optional env vars:**
- `ALLOWED_ORIGINS` - CORS allowed origins (default: "http://localhost:5173")

**Secrets location:**
- `.env` file in project root (git-ignored)
- Copy from `.env.example` template
- No vault/secret management (local .env only)

## Webhooks & Callbacks

**Incoming:**
- None (polling-based client)

**Outgoing:**
- None (uses direct API calls, not webhooks)

## Data Models & Storage

**Core Tables:**

**telegram_sessions:**
- Stores Telethon StringSession for authenticated user
- Schema: `id`, `phone`, `session_string`, `user_id`, `created_at`
- Used for: Session persistence across app restarts

**my_channels:**
- Target channels where posts are published
- Schema: `id`, `tg_id` (Telegram channel ID), `username`, `title`, `created_at`
- Relationship: One-to-many with `source_channels`

**source_channels:**
- Source channels to parse
- Schema: `id`, `username`, `title`, `tg_id`, `my_channel_id` (FK), `prompt` (custom AI prompt), `created_at`
- Relationship: Many-to-one with `my_channels`, one-to-many with `posts`
- Used for: Mapping source→target and storing custom rewrite prompts

**posts:**
- Parsed and processed posts
- Schema: `id`, `source_channel_id` (FK), `message_id`, `original_text`, `rewritten_text`, `media_paths` (JSON), `media_types` (JSON), `status` (enum), `target_channel_id` (FK), `sent_at`, `created_at`
- Status values: `new`, `ready`, `sent`, `discarded`
- Media storage: JSON arrays of file paths and MIME types

**publish_logs:**
- Audit trail of published posts
- Schema: `id`, `post_id` (FK), `source_channel_username`, `target_channel_username`, `original_text_snippet` (300 chars), `rewritten_text_snippet` (300 chars), `media_count`, `published_at`

## API Response Format

**Standard Response:**
```json
{
  "data": <actual response data or null>,
  "error": <error message string or null>
}
```

**Authentication:**
- Session-based via cookies or Authorization header
- All non-auth routes require valid session with authorized user_id

---

*Integration audit: 2026-04-27*
