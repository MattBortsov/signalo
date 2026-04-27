# Coding Conventions

**Analysis Date:** 2026-04-27

## Naming Patterns

**Files:**
- Lowercase with underscores: `telegram_client.py`, `bot_publisher.py`, `ai_rewriter.py`
- Router modules in `routers/` directory: `auth.py`, `channels.py`, `posts.py`, `admin.py`
- Model file: `models.py`
- Configuration: `config.py`
- Database setup: `database.py`
- Dependencies: `deps.py`
- Main entry point: `main.py`

**Functions:**
- Snake case for async and regular functions: `async def fetch_posts()`, `async def init_client()`, `async def get_client()`, `def get_settings()`
- Private/helper functions prefixed with underscore: `_finish_auth()`, `_qr_wait_task()`, `_pending`, `_qr_state`, `_client`
- Function names are descriptive verb-based: `get_db()`, `require_auth()`, `publish_post()`, `rewrite_post()`, `download_media()`

**Variables:**
- Snake case for all variables: `async_session_factory`, `session_string`, `source_channel_id`, `media_paths`, `media_types`
- Module-level singletons prefixed with underscore: `_client`, `_pending`, `_qr_state`
- Type hints using union operator: `str | None`, `dict[str, tuple[str, TelegramClient]]`
- No explicit variable type prefixes

**Types:**
- Pydantic `BaseModel` for request bodies: `SendCodeBody`, `VerifyCodeBody`, `VerifyPasswordBody`, `QrTokenBody`, `AddMyChannelBody`, `PatchPostBody`
- SQLAlchemy ORM models inherit from `Base`: `TelegramSession`, `MyChannel`, `SourceChannel`, `Post`, `PublishLog`
- Table names are snake case plural: `telegram_sessions`, `my_channels`, `source_channels`, `posts`, `publish_logs`

## Code Style

**Formatting:**
- No explicit linter/formatter configuration files found (no `.flake8`, `.pylintrc`, `pyproject.toml`)
- Indentation: 4 spaces (Python standard)
- Line length: No enforced limit visible, but code generally keeps lines under 100 characters
- No trailing whitespace enforced

**Linting:**
- No linting configuration detected in codebase
- No pre-commit hooks or CI configuration visible

## Import Organization

**Order:**
1. Standard library imports: `import os`, `import asyncio`, `from contextlib import asynccontextmanager`, `from typing import Optional`
2. Third-party imports: `from fastapi import`, `from sqlalchemy import`, `from telethon import`, `from openai import`
3. Local imports: `from database import`, `from models import`, `from config import`, `import telegram_client as tc`

**Path Aliases:**
- Telethon client imported as module: `import telegram_client as tc` (used as `tc.init_client()`, `tc.get_client()`, `tc.fetch_posts()`)
- Other local modules imported directly or by name
- No barrel files or path aliases configured

**Import Patterns:**
- Imports appear at the top of files
- Some late imports within functions: `from datetime import datetime` inside routes in `routers/admin.py:25, 28` (considered inefficient)

## Error Handling

**Patterns:**
- FastAPI `HTTPException` for HTTP errors with status codes: `HTTPException(status_code=401, detail="Not authenticated")`, `HTTPException(status_code=404, detail="...")`
- Bare `except Exception as e` clauses for catching all exceptions: `except Exception as e: raise HTTPException(...)`
- Global exception handler in `main.py:55-66` for catching unhandled exceptions and returning `{"data": None, "error": str(exc)}`
- Specific exceptions caught: `SessionPasswordNeededError` from Telethon
- `RuntimeError` for invalid state in `telegram_client.py:29`
- No custom exception classes defined

**Response Format:**
All endpoints return standardized JSON: `{"data": ..., "error": None}` or `{"data": None, "error": "message"}`

## Logging

**Framework:** Standard Python `print()` statements only

**Patterns:**
- Single log statement: `print(f"[startup] Could not restore Telegram session: {e}")` in `main.py:37`
- No structured logging
- No logging framework (no `logging` module usage)
- Errors propagated via exceptions and HTTP responses rather than logged

## Comments

**When to Comment:**
- Inline comments explain algorithm steps: `# Group messages by grouped_id (Telegram albums), ungrouped go solo` in `routers/posts.py:42`
- Section headers with dashes: `# ── QR Code Login ────` in `routers/auth.py:71`
- Explanatory comments on complex logic: `# Each "unit" is a list of messages that form one post` in `routers/posts.py:53`

**JSDoc/TSDoc:**
- No docstrings found on functions or classes
- Type hints used instead of docstring type information: `async def fetch_posts(client: TelegramClient, username: str, limit: int = 20) -> list[tuple[str, str]]`
- Pydantic models have field documentation through field names only

## Function Design

**Size:**
- Small, focused functions: `fetch_posts` = 2 lines, `get_client` = 3 lines, `disconnect_client` = 4 lines
- Router endpoints range from 10-25 lines of logic
- Larger functions in `routers/posts.py:fetch_posts()` (75 lines) handle complex multi-step operations

**Parameters:**
- FastAPI dependency injection via `Depends()`: `db: AsyncSession = Depends(get_db)`, `_=Depends(require_auth)`
- Underscore naming for unused parameters: `_=Depends(require_auth)` (dependency used only for side effects)
- Request bodies as Pydantic models: `body: AddMyChannelBody`
- Query parameters as function arguments: `source_channel_id: int`, `status: str | None = None`

**Return Values:**
- All endpoints return dictionaries matching `{"data": ..., "error": None}`
- Explicit return statements with structured responses
- Async functions return awaitable results: `await db.execute()`, `await client.get_entity()`

## Module Design

**Exports:**
- Routers define module-level `router = APIRouter(...)` object included in main
- Modules export at module level: `async_session_factory`, `Base` from `database.py`
- Settings accessed via function: `get_settings()` with `@lru_cache` for singleton pattern
- Telegram client exposed via functions: `init_client()`, `get_client()`, `disconnect_client()`

**Barrel Files:**
- `routers/__init__.py` is empty
- No barrel file pattern; each router imported explicitly in `main.py:14`

## Async/Await Patterns

**Async Convention:**
- All database operations are async: `async with async_session_factory()`, `await db.execute()`, `await db.commit()`
- All Telegram client operations are async: `await client.connect()`, `await client.get_entity()`, `await client.download_media()`
- Async context managers used: `@asynccontextmanager`, `async with httpx.AsyncClient()`, `async with async_session_factory()`
- Background tasks created with `asyncio.create_task()` in `routers/auth.py:105`
- Sleep used to throttle requests: `await asyncio.sleep(0.3)` in `telegram_client.py:57`

## Type System Usage

**Type Hints:**
- Extensive type hints on function signatures: `async def fetch_posts(client: TelegramClient, username: str, limit: int = 20) -> list[tuple[str, str]]`
- Modern union syntax: `str | None` instead of `Optional[str]`
- Generic types: `dict[str, tuple[str, TelegramClient]]`, `dict[int, list]`, `list[str]`, `list[tuple[str, str]]`
- Return type hints required: `-> None`, `-> str`, `-> list[tuple[str, str]]`

---

*Convention analysis: 2026-04-27*
